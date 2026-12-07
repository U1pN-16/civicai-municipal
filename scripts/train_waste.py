
# Dataset should be exported in Ultralytics YOLO detection format.
from ultralytics import YOLO
model = YOLO("yolo11n.pt")
model.train(data="datasets/waste/data.yaml", epochs=80, imgsz=640, batch=8, project="runs/waste", name="train")
