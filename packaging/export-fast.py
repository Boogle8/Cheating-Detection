"""Export just the two detection classes from the local Ultralytics YOLO11n-seg weights."""

import torch
from ultralytics import YOLO


class Boxes(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.net = YOLO("yolo11n-seg.pt").model.eval().fuse()
        head = self.net.model[-1]
        head.export = head.dynamic = True
        head.format = "onnx"

    def forward(self, image):
        result = self.net(image)[0]
        return result[:, [0, 1, 2, 3, 4, 71], :].transpose(1, 2)


model = Boxes().eval()
example = torch.zeros(1, 3, 160, 256)
with torch.no_grad():
    print(model(example).shape)
    torch.onnx.export(
        model,
        example,
        ".private/fast.onnx",
        dynamic_axes={"image": {2: "height", 3: "width"}, "boxes": {1: "anchors"}},
        dynamo=False,
        opset_version=17,
        input_names=["image"],
        output_names=["boxes"],
    )
