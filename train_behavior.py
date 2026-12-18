"""Train only on consented, cropped and labelled staged examples."""

from pathlib import Path

from ultralytics import YOLO

if __name__ == "__main__":
    data = Path(".private/behavior").resolve()
    for split in ["train", "val"]:
        for label in ["normal", "turn", "note"]:
            if not any((data / split / label).glob("*")):
                raise SystemExit(f"Missing examples: {split}/{label}")
    net = YOLO("yolo11n-cls.pt")
    net.train(
        data=str(data),
        epochs=25,
        imgsz=224,
        batch=8,
        workers=0,
        device="cpu",
        project=str(data.parent / "runs"),
        name="behavior",
    )
    print(net.trainer.best)
