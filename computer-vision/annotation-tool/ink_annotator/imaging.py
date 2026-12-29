import hashlib
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .schema import Box


def read_image(path):
    with Image.open(path) as photo:
        orientation = int(photo.getexif().get(274, 1))
        image = cv2.cvtColor(np.asarray(photo.convert("RGB")), cv2.COLOR_RGB2BGR)
    return image, orientation


def write_image(path: Path, image):
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, payload = cv2.imencode(".png", image)
    if not ok:
        raise ValueError(f"Could not encode image: {path}")
    path.write_bytes(payload.tobytes())


def fingerprints(image):
    sha = hashlib.sha256(str(image.shape).encode())
    sha.update(np.ascontiguousarray(image))
    thumbnail = cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (9, 8), interpolation=cv2.INTER_AREA)
    if np.std(thumbnail) < 5:
        return sha.hexdigest(), None
    bits = thumbnail[:, 1:] > thumbnail[:, :-1]
    return sha.hexdigest(), int.from_bytes(np.packbits(bits).tobytes(), "big")


def orient(image, orientation):
    # Edge coordinates use W and H. OpenCV rotations move pixel centers by W-1 and H-1.
    h, w = image.shape[:2]
    choices = {
        1: (lambda a: a, [[1, 0, 0], [0, 1, 0]]),
        2: (lambda a: cv2.flip(a, 1), [[-1, 0, w], [0, 1, 0]]),
        3: (lambda a: cv2.rotate(a, cv2.ROTATE_180), [[-1, 0, w], [0, -1, h]]),
        4: (lambda a: cv2.flip(a, 0), [[1, 0, 0], [0, -1, h]]),
        5: (cv2.transpose, [[0, 1, 0], [1, 0, 0]]),
        6: (lambda a: cv2.rotate(a, cv2.ROTATE_90_CLOCKWISE), [[0, -1, h], [1, 0, 0]]),
        7: (lambda a: cv2.flip(cv2.transpose(a), -1), [[0, -1, h], [-1, 0, w]]),
        8: (lambda a: cv2.rotate(a, cv2.ROTATE_90_COUNTERCLOCKWISE), [[0, 1, 0], [-1, 0, w]]),
    }
    operation, matrix = choices.get(orientation, choices[1])
    return operation(image), np.array([*matrix, [0, 0, 1]], dtype=float)


def document_corners(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    min_area = image.shape[0] * image.shape[1] * .45
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:10]:
        if cv2.contourArea(contour) < min_area:
            break
        polygon = cv2.approxPolyDP(contour, .02 * cv2.arcLength(contour, True), True)
        if len(polygon) == 4 and cv2.isContourConvex(polygon):
            points = polygon.reshape(4, 2)
            by_y = points[np.argsort(points[:, 1])]
            top = sorted(by_y[:2], key=lambda p: p[0])
            bottom = sorted(by_y[2:], key=lambda p: p[0], reverse=True)
            return np.float32([*top, *bottom])
    return None


def perspective(image, corners):
    tl, tr, br, bl = np.float32(corners)
    width = round(max(np.linalg.norm(tr-tl), np.linalg.norm(br-bl)))
    height = round(max(np.linalg.norm(bl-tl), np.linalg.norm(br-tr)))
    contour = np.array([tl, tr, br, bl])
    if width < 2 or height < 2 or not cv2.isContourConvex(contour):
        raise ValueError("Perspective correction needs four convex corners ordered TL, TR, BR, BL")
    target = np.float32([(0, 0), (width, 0), (width, height), (0, height)])
    matrix = cv2.getPerspectiveTransform(contour, target)
    return warp(image, matrix, width, height), matrix


def warp(image, edge_matrix, width, height):
    shift = np.array([[1., 0, .5], [0, 1., .5], [0, 0, 1.]])
    center_matrix = np.linalg.inv(shift) @ edge_matrix @ shift
    return cv2.warpPerspective(image, center_matrix, (width, height), borderValue=(255, 255, 255))


def deskew(image):
    h, w = image.shape[:2]
    reduced = cv2.resize(image, None, fx=min(1., 1200/w), fy=min(1., 1200/w)) if w > 1200 else image
    gray = cv2.cvtColor(reduced, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, 35, minLineLength=max(20, reduced.shape[1] // 20), maxLineGap=12)
    angles = []
    if lines is not None:
        for x0, y0, x1, y1 in lines[:, 0]:
            angle = (np.degrees(np.arctan2(y1-y0, x1-x0)) + 90) % 180 - 90
            if abs(angle) <= 15:
                angles.append(angle)
    if not angles or abs(angle := float(np.median(angles))) < .25:
        return image, np.eye(3)
    matrix = np.vstack((cv2.getRotationMatrix2D((w/2, h/2), angle, 1), [0, 0, 1]))
    corners = np.float32([[[0, 0], [w, 0], [w, h], [0, h]]])
    transformed = cv2.perspectiveTransform(corners, matrix)[0]
    low = np.floor(transformed.min(axis=0))
    high = np.ceil(transformed.max(axis=0))
    matrix[:2, 2] -= low
    width, height = map(int, high-low)
    return warp(image, matrix, width, height), matrix


def preprocess(image, exif, options):
    result, matrix = orient(image, exif if options.get("orientation", True) else 1)
    rotate = int(options.get("rotate", 0)) % 360
    if rotate not in {0, 90, 180, 270}:
        raise ValueError("rotate must be a multiple of 90 degrees")
    if rotate:
        result, step = orient(result, {90: 6, 180: 3, 270: 8}[rotate])
        matrix = step @ matrix
    corners = options.get("perspective_points")
    if corners or options.get("perspective"):
        corners = np.float32(corners) if corners else document_corners(result)
        if corners is not None:
            result, step = perspective(result, corners)
            matrix = step @ matrix
    if options.get("deskew"):
        result, step = deskew(result)
        matrix = step @ matrix
    if options.get("denoise"):
        result = cv2.medianBlur(result, 3)
    if options.get("contrast"):
        lightness, a, b = cv2.split(cv2.cvtColor(result, cv2.COLOR_BGR2LAB))
        lightness = cv2.createCLAHE(clipLimit=2.0).apply(lightness)
        result = cv2.cvtColor(cv2.merge((lightness, a, b)), cv2.COLOR_LAB2BGR)
    if options.get("max_side"):
        limit = int(options["max_side"])
        if limit < 32:
            raise ValueError("max_side must be at least 32")
        h, w = result.shape[:2]
        if max(h, w) > limit:
            scale = limit / max(h, w)
            width, height = max(1, round(w*scale)), max(1, round(h*scale))
            result = cv2.resize(result, (width, height), interpolation=cv2.INTER_AREA)
            matrix = np.diag([width/w, height/h, 1]) @ matrix
    return result, matrix


def transform_box(box: Box, matrix):
    x0, y0, x1, y1 = box.xyxy
    corners = np.float64([[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]])
    coords = cv2.perspectiveTransform(corners, matrix)[0]
    box.xyxy = tuple(round(float(value), 6) for value in (*coords.min(axis=0), *coords.max(axis=0)))
