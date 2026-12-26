'use strict';

(() => {
  const form = $('uploadForm');
  const modal = $('uploadDialog');
  const submit = $('submitUpload');
  const custom = () => form.elements.source.value === 'custom';
  const file = id => $(id).files[0];
  let worker;
  let meta;
  function status(message = '', processing = false) {
    $('uploadError').hidden = !message;
    $('uploadError').textContent = message;
    submit.disabled = processing;
    submit.classList.toggle('busy', processing);
    submit.lastElementChild.textContent = processing ? 'Preparing data…' : custom() ? 'Analyze upload' : 'Match AIS';
  }
  function stop() {
    worker?.terminate();
    worker = null;
    status();
  }
  function process(data, complete) {
    stop();
    status('',true);
    worker = new Worker('/static/upload-worker.js');
    worker.onerror = () => {
      stop();
      status('Could not read the files. Retry with a smaller, tiled GeoTIFF.');
    };
    worker.onmessage = ({data}) => {
      if (data.progress) {
        submit.lastElementChild.textContent = data.progress;
        return;
      }
      stop();
      if (data.error) status(data.error);
      else complete(data);
    };
    worker.postMessage(data);
  }
  function updateForm() {
    stop();
    $('radarFields').hidden = $('radarFields').disabled = !custom();
    $('archiveSource').hidden = custom();
    $('csvOptional').hidden = $('aisFile').required = !custom();
    $('archiveInfo').textContent = date(archiveTile)+' · '+archiveTile.utc.slice(11,19)+' UTC · Tile '+count(tiles.indexOf(archiveTile)+1);
    if (custom() && file('rasterFile') && !meta) inspect();
  }
  function inspect() {
    stop();
    if (meta) {
      $('product').value = 'auto';
      $('units').value = 'db';
    }
    meta = null;
    $('rasterInfo').hidden = $('windowFields').hidden = $('bandChoices').hidden = $('vhField').hidden = true;
    $('vhFile').required = false;
    $('vhFile').value = '';
    $('vhName').textContent = 'Add matching VH (optional)';
    $('removeVH').hidden = true;
    const raster = file('rasterFile');
    $('rasterName').textContent = raster?.name || 'Choose a GeoTIFF';
    if (!raster) return;
    if (/_VH_\(Raw\)\.tiff?$/i.test(raster.name))
      return status('Choose the Raw VV file first, then add Raw VH below it.');
    process({inspect:raster}, data => {
      meta = data.meta;
      const {width,height,epsg,bands} = meta;
      $('rasterInfo').textContent = width+' × '+height+' px · EPSG:'+epsg+' · '+bands+(bands===1?' band':' bands');
      $('rasterInfo').hidden = false;
      $('vhField').hidden = bands !== 1;
      $('bandChoices').hidden = bands === 1;
      for (const id of ['vvBand','vhBand']) {
        $(id).replaceChildren(...Array.from({length:bands},(_,i) => new Option('Band '+(i+1),i)));
      }
      $('vhBand').selectedIndex = bands > 1 ? 1 : 0;
      $('vhBand').add(new Option('None · VV only',-1));
      if (/_VV_\(Raw\)\.tiff?$/i.test(raster.name)) {
        $('product').value = 'copernicus';
        $('units').value = 'linear';
      }
      const w = Math.min(1024,width), h = Math.min(1024,height);
      $('offsetX').value = Math.floor((width-w)/2);
      $('offsetY').value = Math.floor((height-h)/2);
      $('windowWidth').value = w;
      $('windowHeight').value = h;
      $('windowName').textContent = width>w || height>h ? 'Select a window · up to 1,024 × 1,024 px' : 'Adjust radar window';
      $('windowFields').open = width>w || height>h;
      $('windowFields').hidden = false;
    });
  }
  $('rasterFile').onchange = inspect;
  $('vhFile').onchange = () => {
    stop();
    if (/_VV_\(Raw\)\.tiff?$/i.test(file('vhFile')?.name || '')) {
      $('vhFile').value = '';
      status('The optional file should be Raw VH. Leave it empty for VV only.');
    }
    $('vhName').textContent = file('vhFile')?.name || 'Add matching VH (optional)';
    $('removeVH').hidden = !file('vhFile');
  };
  $('removeVH').onclick = () => {
    $('vhFile').value = '';
    $('vhFile').onchange();
  };
  $('product').onchange = () => {
    if ($('product').value==='copernicus') $('units').value='linear';
    if ($('product').value==='gee') $('units').value='db';
  };
  $('aisFile').onchange = () => {
    // Choosing AIS while the TIFF header is being read must not cancel inspection.
    if (!custom() || meta || !worker) stop();
    $('csvName').textContent = file('aisFile')?.name || 'Choose an AIS CSV';
    $('removeAIS').hidden = !file('aisFile');
  };
  $('removeAIS').onclick = () => {
    $('aisFile').value = '';
    $('aisFile').onchange();
  };
  for (const radio of form.elements.source) radio.onchange = updateForm;
  form.oninput = () => {if (worker && meta) stop()};
  $('openUpload').onclick = () => {
    updateForm();
    modal.showModal();
  };
  modal.addEventListener('close',stop);
  form.onsubmit = event => {
    event.preventDefault();
    if (worker || loading) return;
    if (custom() && !meta) return inspect();
    const utc = custom() ? new Date($('acquired').value+'Z').toISOString() : archiveTile.utc;
    const options = custom() ? {
      product:$('product').value,
      file:file('rasterFile'),vhFile:file('vhFile'),units:$('units').value,orbit:$('uploadOrbit').value,
      x:Number($('offsetX').value),y:Number($('offsetY').value),
      width:Number($('windowWidth').value),height:Number($('windowHeight').value),
      vv:Number($('vvBand').value),vh:Number($('vhBand').value)
    } : null;
    process({options,csv:file('aisFile'),utc},({radar,reports}) => {
      modal.close();
      run({radar,reports,utc,catalog_id:radar ? null : archiveTile.id});
    });
  };
})();
