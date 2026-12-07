
# Use a custom annotated drainage dataset in YOLO detection format.
from ultralytics import YOLO
model = YOLO("yolo11n.pt")
model.train(data="datasets/drainage/data.yaml", epochs=100, imgsz=640, batch=8, project="runs/drainage", name="train")
