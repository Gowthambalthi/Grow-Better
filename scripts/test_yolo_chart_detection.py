"""
scripts/test_yolo_chart_detection.py
------------------------------------
Test the pretrained Hugging Face YOLOv8 stock pattern detection model
(foduucom/stockmarket-pattern-detection-yolov8) on generated chart images.
Compare AI / Deep Learning detections against Geometric Angle detections.
"""

import os, glob
from ultralytics import YOLO
import cv2

MODEL_PATH = r"C:\Users\goutham\.cache\huggingface\hub\models--foduucom--stockmarket-pattern-detection-yolov8\snapshots\31bbb9abc9843dc3d9c08349507c178cde56be31\model.pt"
IMG_DIR = r"C:\Users\goutham\.gemini\antigravity\brain\9c0e395d-4da1-41cb-8c07-6407a7c69969"
OUT_DIR = os.path.join(IMG_DIR, "yolo_detections")
os.makedirs(OUT_DIR, exist_ok=True)

test_images = [
    "gipcl_geometric_verified_win.png",
    "goldiam_geometric_flat_base_rejection.png",
    "macro_backtest_02_CUP_AND_HANDLE_NAVA_WIN.png",
    "macro_backtest_03_ASCENDING_TRIANGLE_PFC_WIN.png",
    "macro_backtest_04_SYMMETRICAL_TRIANGLE_MCX_WIN.png",
    "macro_backtest_05_INVERSE_HS_SHAKTIPUMP_WIN.png",
    "macro_backtest_08_ASCENDING_TRIANGLE_GOLDIAM_LOSS.png",
]

print(f"Loading YOLOv8 Model from {MODEL_PATH}...")
model = YOLO(MODEL_PATH)
print("Model loaded. Classes:", model.names)

print("\nRunning Inference on Selected Backtest Charts:")
print("=" * 80)

for img_name in test_images:
    img_path = os.path.join(IMG_DIR, img_name)
    if not os.path.exists(img_path):
        print(f"File not found: {img_name}")
        continue

    results = model.predict(source=img_path, conf=0.15, save=False, verbose=False)
    res = results[0]
    boxes = res.boxes

    print(f"\nImage: {img_name}")
    if len(boxes) == 0:
        print("  -> No pattern detected by YOLO at conf >= 0.15")
    else:
        for b in boxes:
            cls_id = int(b.cls[0])
            cls_name = model.names[cls_id]
            conf = float(b.conf[0])
            xyxy = [round(float(x), 1) for x in b.xyxy[0]]
            print(f"  -> Detected: '{cls_name}' | Confidence: {conf:.1%} | Bounding Box: {xyxy}")

    # Save annotated image
    annotated = res.plot()
    out_path = os.path.join(OUT_DIR, f"yolo_{img_name}")
    cv2.imwrite(out_path, annotated)

print("\n" + "=" * 80)
print(f"Saved annotated YOLO detection images to: {OUT_DIR}")
