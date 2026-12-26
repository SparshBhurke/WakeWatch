'use strict';
// Only the selected numeric window leaves the browser. Do not send file names or TIFF tags.
importScripts('/static/vendor/geotiff.min.js','/static/vendor/papaparse.min.js');

async function inspect(file) {
  let image, bounds, res, keys;
  try {
    image = await (await GeoTIFF.fromBlob(file)).getImage();
    keys = image.getGeoKeys();
    bounds = image.getBoundingBox();
    res = image.getResolution();
  } catch {
    throw Error('Cannot read this GeoTIFF. Use a calibrated, georeferenced VV/VH export.');
  }
  const epsg = keys?.ProjectedCSTypeGeoKey ?? keys?.GeographicTypeGeoKey;
  const width = image.getWidth(), height = image.getHeight(), bands = image.getSamplesPerPixel();
  if (![4326,3857].includes(epsg) && !(epsg>=32601 && epsg<=32660 || epsg>=32701 && epsg<=32760))
    throw Error('Use WGS84 UTM, EPSG:4326 or EPSG:3857 georeferencing.');
  if (!(res[0]>0 && res[1]<0) || !bounds.every(Number.isFinite) ||
      Math.abs(width*res[0] - bounds[2] + bounds[0]) > 1e-4 ||
      Math.abs(height*res[1] - bounds[1] + bounds[3]) > 1e-4)
    throw Error('Reproject to a north-up GeoTIFF before uploading.');
  if (keys.GTRasterTypeGeoKey === 2) {
    bounds = bounds.map((v,i) => v - res[i%2]/2);
  }
  if (Math.min(width,height)<128 || bands>16 || width>200000 || height>200000)
    throw Error('Use a radar grid at least 128 pixels on each side with up to 16 bands.');
  if (image.getTileWidth()*image.getTileHeight()*bands>16777216)
    throw Error('This TIFF has oversized internal blocks. Re-export as a tiled GeoTIFF.');
  return {image, meta:{width,height,epsg,bands,bounds}};
}

async function readRadar(options) {
  const {meta,image}=await inspect(options.file);
  const {x,y,width,height,orbit}=options;
  if (![x,y,width,height].every(Number.isInteger) || Math.min(x,y)<0 ||
      Math.min(width,height)<128 || Math.max(width,height)>1024 ||
      x+width>meta.width || y+height>meta.height)
    throw Error('Choose a window inside the source image, 128–1,024 pixels on each side.');
  let vhImage=meta.bands===1 || options.vh===-1 ? null : image;
  if (meta.bands===1 && options.vhFile) {
    const second = await inspect(options.vhFile);
    if (second.meta.bands!==1 || second.meta.epsg!==meta.epsg || meta.width!==second.meta.width ||
        meta.height!==second.meta.height || meta.bounds.some((v,i)=>Math.abs(v-second.meta.bounds[i])>1e-7))
      throw Error('The VV and VH files must use the same grid, resolution and extent.');
    vhImage=second.image;
  } else if (meta.bands>1 && options.vv===options.vh) {
    throw Error('Select different bands for VV and VH.');
  }
  const window=[x,y,x+width,y+height];
  const read = async (img,samples) => {
    try { return await img.readRasters({window,samples,interleave:false}); }
    catch { throw Error('Unable to decode pixels. Try an uncompressed, LZW or Deflate GeoTIFF.'); }
  };
  const [vv,vh] = !vhImage ? await read(image,[options.vv]) : meta.bands===1
    ? [(await read(image,[0]))[0],(await read(vhImage,[0]))[0]]
    : await read(image,[options.vv,options.vh]);
  const [w,s,e,n]=meta.bounds;
  const dx=(e-w)/meta.width, dy=(n-s)/meta.height;
  const bounds=[w+dx*x,n-dy*(y+height),w+dx*(x+width),n-dy*y];
  const nodata=[image.getGDALNoData(),vhImage?.getGDALNoData()];
  const size=width*height;
  const pixels=new Uint8Array(size*4);
  const packed=new DataView(pixels.buffer);
  let usable=0, negative=0, paired=0, different=0;
  for (let i=0;i<size;i++) {
    let a=vv[i], b=vh?.[i];
    const blank=a===0 && b===0;
    const missingVV=a===nodata[0] || blank, missingVH=b===nodata[1] || blank;
    if (options.units==='linear') {
      a=10*Math.log10(a);
      b=10*Math.log10(b);
    }
    const validVV=!missingVV && a > -75 && a < 60;
    const validVH=!missingVH && b > -75 && b < 60;
    if (validVV) {
      usable++;
      if (a<0) negative++;
      if (validVH) {
        paired++;
        if (a!==b) different++;
      }
    }
    packed.setInt16(i*2,validVV ? Math.round(a*100) : -10000,true);
    packed.setInt16((size+i)*2,validVH ? Math.round(b*100) : -10000,true);
  }
  if (usable<size*.1 || negative<usable*.1)
    throw Error('Too few valid backscatter values. Check dB vs linear power, band order and nodata.');
  if (paired && !different) throw Error('The selected bands are identical. Select a different VH band or use VV only.');
  const parts=[];
  for (let i=0;i<pixels.length;i+=24576) parts.push(btoa(String.fromCharCode(...pixels.subarray(i,i+24576))));
  return {width,height,bounds,epsg:meta.epsg,orbit,product:options.product,pixels:parts.join('')};
}

function seconds(value) {
  let iso=value.trim().replace(' ','T');
  if (!/^\d{4}-\d\d-\d\dT\d\d:\d\d/.test(iso)) return NaN;
  if (!/(Z|[+-]\d\d:?\d\d)$/i.test(iso)) iso+='Z';
  return Date.parse(iso)/1000;
}

function readAIS(file,utc) {
  const time=Date.parse(utc)/1000;
  const reports=[];
  let invalid=0, total=0;
  const aliases = {timestamp:'basedatetime',datetime:'basedatetime',time:'basedatetime',
    latitude:'lat',longitude:'lon',lng:'lon',speed:'sog',course:'cog',vessellength:'length'};
  const numeric=v=>v?.trim() && Number.isFinite(Number(v)) ? Number(v) : null;
  return new Promise((resolve,reject)=>{
    Papa.parse(file,{
      header:true,delimiter:',',skipEmptyLines:'greedy',chunkSize:512*1024,
      transformHeader:header=>{
        const key=header.toLowerCase().replace(/[^a-z0-9]/g,'');
        return Object.hasOwn(aliases,key) ? aliases[key] : key;
      },
      chunk({data,meta,errors},parser) {
        const fail=msg=>{reject(Error(msg));parser.abort()};
        if (!['mmsi','basedatetime','lat','lon'].every(key=>meta.fields.includes(key)))
          return fail('CSV needs MMSI, BaseDateTime, LAT and LON headers. Use comma-separated UTF-8.');
        if (errors.some(e=>e.type==='Quotes')) return fail('Invalid quoting in the AIS CSV.');
        for (const r of data) {
          total++;
          const t=seconds(r.basedatetime||''), m=(r.mmsi||'').trim();
          const lon=numeric(r.lon),lat=numeric(r.lat);
          if (!Number.isFinite(t) || !/^\d{9}$/.test(m) || m==='000000000' ||
              lat==null || lon==null || Math.abs(lat)>90 || Math.abs(lon)>180) {invalid++;continue}
          if (Math.abs(t-time)>300) continue;
          reports.push([m,t,lon,lat,numeric(r.sog),numeric(r.cog),numeric(r.length)]);
          if (reports.length>20000) return fail('Over 20,000 reports within ±5 minutes. Filter the CSV to your area.');
        }
        postMessage({progress:'Reading AIS · '+total.toLocaleString('en-US')+' rows'});
      },
      complete:()=>{
        if (!reports.length) return reject(Error('No valid AIS fixes within ±5 minutes. Check UTC, nine-digit MMSIs and coordinates.'));
        resolve({reports,invalid,total});
      },
      error:()=>reject(Error('Could not read this AIS file.'))
    });
  });
}

self.onmessage=async ({data})=>{
  try {
    if (data.inspect) {
      const {meta}=await inspect(data.inspect);
      postMessage({meta});
      return;
    }
    const radar=data.options ? await readRadar(data.options) : null;
    const ais=data.csv ? await readAIS(data.csv,data.utc) : {reports:[],invalid:0,total:0};
    postMessage({radar,...ais});
  } catch (error) {
    postMessage({error:error.message});
  }
};
