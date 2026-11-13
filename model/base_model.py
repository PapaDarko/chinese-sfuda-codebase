import torch
import torch.nn as nn
import torchvision
import pandas as pd
import numpy as np

from torch.utils.data import Dataset, DataLoader
from torchvision.models import ResNet50_Weights
from torchvision.models.detection import FasterRCNN
from torchvision.models.detection.backbone_utils import resnet_fpn_backbone

print("PyTorch:", torch.__version__)
print("Torchvision:", torchvision.__version__)
print("GPU:", torch.cuda.is_available())

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print("Using:", device)

# Exit if using CPU
if device.type == "cpu":
    raise RuntimeError("CUDA is not available, recommended to use CUDA for this project.")

NUM_CLASSES = 3 # background, ACC, SCC

# Construct ResNet 50 with FPN and BatchNorm enabled
backbone = resnet_fpn_backbone(
    model_name="resnet50",
    weights=ResNet50_Weights.DEFAULT,
    norm_layer=nn.BatchNorm2d,
)

# Construct Faster R-CNN with the backbone
model = FasterRCNN(
    backbone=backbone,
    num_classes=NUM_CLASSES,
    min_size=512, 
    max_size=512, # prevent inputs from not being 512 x 512
)

model.to(device)

# Check for BatchNorm layers
batch_norm_layers = [
    module for module in model.modules() if isinstance(module, nn.BatchNorm2d)
]
print("BatchNorm layers:", len(batch_norm_layers))
for i, layer in enumerate(batch_norm_layers):
    print(f"BatchNorm layer {i}: {layer}")

# Check for FrozenBatchNorm layers without imports
frozen_batch_norm_layers = [
    name for name, module in model.named_modules() if type(module).__name__ == "FrozenBatchNorm2d"
    
]
print("FrozenBatchNorm layers:", len(frozen_batch_norm_layers))
for i, name in enumerate(frozen_batch_norm_layers):
    print(f"FrozenBatchNorm layer {i}: {name}")