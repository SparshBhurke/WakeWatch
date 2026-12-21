import torch


def unet(pretrained=False):
    import segmentation_models_pytorch as smp
    from torchvision.models import ResNet34_Weights, resnet34

    net = smp.Unet(encoder_name="resnet34", encoder_weights=None, in_channels=3, classes=1)
    if pretrained:
        state = resnet34(weights=ResNet34_Weights.DEFAULT).state_dict()
        net.encoder.load_state_dict({k: v for k, v in state.items() if not k.startswith("fc.")})
    return net


def load_model(path, device):
    ckpt = torch.load(path, map_location="cpu", weights_only=True)
    model = unet()
    model.load_state_dict(ckpt["weights"])
    return model.eval().to(device), ckpt["limits"], ckpt["threshold"]
