"""Split a table photo into playmat regions using contours or a fixed grid."""

import argparse
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def detect_regions(image, cv2, np):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (7, 7), 0), 35, 110)
    edges = cv2.dilate(edges, None, iterations=1)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    height, width = image.shape[:2]
    image_area = height * width
    regions = []
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        area = cv2.contourArea(contour)
        if not image_area * 0.08 <= area <= image_area * 0.78:
            continue
        perimeter = cv2.arcLength(contour, True)
        polygon = cv2.approxPolyDP(contour, 0.025 * perimeter, True)
        if len(polygon) != 4:
            continue
        x, y, box_width, box_height = cv2.boundingRect(polygon)
        ratio = box_width / max(box_height, 1)
        if not 0.45 <= ratio <= 2.5:
            continue
        if any(
            cv2.contourArea(previous) > area * 0.8
            and cv2.boundingRect(previous)[0] <= x
            and cv2.boundingRect(previous)[1] <= y
            for previous, _ in regions
        ):
            continue
        points = polygon.reshape(4, 2).astype("float32")
        sums = points.sum(axis=1)
        diffs = np.diff(points, axis=1).reshape(4)
        ordered = np.array([points[np.argmin(sums)], points[np.argmin(diffs)], points[np.argmax(sums)], points[np.argmax(diffs)]], dtype="float32")
        regions.append((contour, ordered))
    regions.sort(key=lambda item: (cv2.boundingRect(item[0])[1], cv2.boundingRect(item[0])[0]))
    if not regions:
        # Low-contrast mat boundaries can disappear in Canny edges. A saturated
        # mat against a neutral surface remains separable in HSV color space.
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        saturated = cv2.inRange(hsv, (0, 100, 50), (180, 255, 255))
        close_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
        saturated = cv2.morphologyEx(
            saturated, cv2.MORPH_CLOSE, close_kernel, iterations=2
        )
        color_contours, _ = cv2.findContours(
            saturated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        for contour in sorted(color_contours, key=cv2.contourArea, reverse=True):
            area = cv2.contourArea(contour)
            if not image_area * 0.08 <= area <= image_area * 0.95:
                continue
            perimeter = cv2.arcLength(contour, True)
            polygon = cv2.approxPolyDP(contour, 0.025 * perimeter, True)
            if len(polygon) != 4:
                continue
            x, y, box_width, box_height = cv2.boundingRect(polygon)
            ratio = box_width / max(box_height, 1)
            if not 0.45 <= ratio <= 2.5:
                continue
            points = polygon.reshape(4, 2).astype("float32")
            sums = points.sum(axis=1)
            diffs = np.diff(points, axis=1).reshape(4)
            ordered = np.array(
                [
                    points[np.argmin(sums)],
                    points[np.argmin(diffs)],
                    points[np.argmax(sums)],
                    points[np.argmax(diffs)],
                ],
                dtype="float32",
            )
            return [ordered]
    return [points for _, points in regions]


def grid_regions(image, rows, columns):
    height, width = image.shape[:2]
    return [
        (int(column * width / columns), int(row * height / rows),
         int((column + 1) * width / columns), int((row + 1) * height / rows))
        for row in range(rows) for column in range(columns)
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Table photo path")
    parser.add_argument("--output-dir", default="results/playmat_regions")
    parser.add_argument("--rows", type=int, default=2)
    parser.add_argument("--columns", type=int, default=2)
    parser.add_argument("--grid", action="store_true", help="Use a fixed grid instead of contour detection")
    args = parser.parse_args()
    if args.rows < 1 or args.columns < 1:
        parser.error("rows and columns must be positive")
    try:
        import cv2
        import numpy as np
    except ImportError as error:
        raise SystemExit("Install OpenCV and NumPy to split table photos.") from error
    image = cv2.imread(str(Path(args.image)))
    if image is None:
        raise SystemExit("Could not read the supplied image.")

    output = Path(args.output_dir).resolve()
    try:
        output.relative_to(ROOT)
    except ValueError as error:
        raise SystemExit("Output directory must stay inside the project directory") from error
    output.mkdir(parents=True, exist_ok=True)
    if args.grid:
        for index, (x1, y1, x2, y2) in enumerate(grid_regions(image, args.rows, args.columns), start=1):
            cv2.imwrite(str(output / f"region_{index:02}.jpg"), image[y1:y2, x1:x2])
        count = args.rows * args.columns
    else:
        regions = detect_regions(image, cv2, np)
        for index, points in enumerate(regions, start=1):
            width = max(1, int(max(np.linalg.norm(points[0] - points[1]), np.linalg.norm(points[2] - points[3]))))
            height = max(1, int(max(np.linalg.norm(points[0] - points[3]), np.linalg.norm(points[1] - points[2]))))
            target = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype="float32")
            crop = cv2.warpPerspective(image, cv2.getPerspectiveTransform(points, target), (width, height))
            cv2.imwrite(str(output / f"region_{index:02}.jpg"), crop)
        count = len(regions)
        if count == 0:
            raise SystemExit("No playmat regions found. Retry with --grid and adjust --rows/--columns.")
    print(f"Wrote {count} playmat region image(s) to {output}")


if __name__ == "__main__":
    main()
