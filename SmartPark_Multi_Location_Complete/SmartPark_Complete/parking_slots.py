"""Small OpenCV demonstration for parking-slot image analysis.

This is a grid-based prototype, not a trained vehicle-detection model. It draws
12 regions over an uploaded image and estimates occupancy from edge density
and image variation. The result is advisory and never changes database status.
"""
from pathlib import Path
import cv2


def analyze_parking_image(source_path: str, output_path: str, columns: int = 4, rows: int = 3):
    image = cv2.imread(str(source_path))
    if image is None:
        raise ValueError("OpenCV could not read this image. Use a JPG or PNG photo.")

    height, width = image.shape[:2]
    if width < columns * 20 or height < rows * 20:
        raise ValueError("The image is too small. Please upload a larger parking-lot image.")

    results = []
    slot_number = 1
    for row in range(rows):
        for col in range(columns):
            x1 = int(col * width / columns)
            x2 = int((col + 1) * width / columns)
            y1 = int(row * height / rows)
            y2 = int((row + 1) * height / rows)
            roi = image[y1:y2, x1:x2]
            gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
            blurred = cv2.GaussianBlur(gray, (5, 5), 0)
            edges = cv2.Canny(blurred, 60, 150)
            edge_density = float((edges > 0).mean())
            variation = float(gray.std())

            # A simple visual heuristic for an academic prototype.
            occupied = edge_density >= 0.055 and variation >= 24.0
            label = "OCCUPIED?" if occupied else "AVAILABLE?"
            color = (30, 70, 220) if occupied else (40, 170, 70)
            cv2.rectangle(image, (x1 + 3, y1 + 3), (x2 - 3, y2 - 3), color, 3)
            cv2.putText(image, f"{slot_number}: {label}", (x1 + 10, y1 + 28),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2, cv2.LINE_AA)
            results.append({
                "slot": f"CV-{slot_number:02d}",
                "suggestion": "Occupied" if occupied else "Available",
                "edge_density": round(edge_density, 3),
                "variation": round(variation, 1),
            })
            slot_number += 1

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output_path), image):
        raise ValueError("Could not save the annotated image.")
    return results
