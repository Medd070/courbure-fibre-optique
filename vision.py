import math

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d


def separate_cables(mask, min_area):
    # Composantes connexes
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    colors = np.zeros(count, dtype=np.uint8)
    regions = []
    # Filtrage par aire
    for i in range(1, count):
        x, y, w, h, area = stats[i]
        if min_area <= area < 0.45 * mask.size:
            colors[i] = 255
            regions.append((i, x, y, w, h))
    clean = colors[labels]
    return clean, labels, regions


def local_radii(points, mm_per_pixel, window_mm):
    points, spacing = resample(points)
    count = len(points)
    radii = np.full(count, np.nan)

    if mm_per_pixel is None:
        return points, radii, "Calibration requise"

    # Fenêtre de mesure
    distance = mm_per_pixel * spacing
    half = round((window_mm / 2) / distance)

    # Rayons locaux
    for i in range(half, count - half):
        a = points[i - half]
        b = points[i]
        c = points[i + half]
        radii[i] = circle_radius(a, b, c) * mm_per_pixel
    return points, radii, ""


def circle_radius(a, b, c):

    base = math.dist(a, c)
    if base < 1:
        return np.nan

    x, y = b - a
    dx, dy = c - a

    # Aire du triangle
    det = x * dy - y * dx
    area = abs(det) / 2
    # Hauteur
    height = (2 * area) / base

    if height < 0.8:
        return np.inf

    # Rayon en pixels
    return math.dist(a, b) * math.dist(b, c) / (2 * height)


def check_radius(points, radii, scale, limit):
    valid = radii[~np.isnan(radii)]
    if scale is None or len(valid) == 0:
        return np.nan, "UNKNOWN", []

    minimum = valid.min()
    # Tolérance d'un demi-pixel
    margin = 0.5 * scale
    critical_points = []
    consecutive = 0

    # Points consécutifs sous le seuil
    for i, radius in enumerate(radii):
        if radius < limit - margin:
            consecutive += 1
        else:
            consecutive = 0

        if consecutive == 3:
            critical_points.extend(points[i - 2:i + 1])
        elif consecutive > 3:
            critical_points.append(points[i])

    if critical_points:
        return minimum, "CRITICAL", critical_points
    return minimum, "OK", []


def summary(mask, cables, scale):
    minima = []
    status = "OK"
    note = ""

    # État global
    for cable in cables:
        if not np.isnan(cable["minimum"]):
            minima.append(cable["minimum"])
        if cable["status"] == "CRITICAL":
            status = "CRITICAL"
        elif cable["status"] == "UNKNOWN" and status != "CRITICAL":
            status = "UNKNOWN"

        if cable["note"]:
            note = cable["note"]

    minimum = min(minima, default=np.nan)

    if scale is None:
        status = "UNCALIBRATED"
    elif not cables:
        status = "NO_CABLE"

    return dict(scale=scale, mask=mask, cables=cables,minimum=minimum, status=status, note=note)


def resample(points, step=1.5):

    # Distances cumulées
    dx, dy = np.diff(points, axis=0).T
    distances = np.insert(np.cumsum(np.hypot(dx, dy)), 0, 0)
    length = distances[-1]

    # Rééchantillonnage
    intervals = max(2, int(length / step))
    positions = np.linspace(0, length, intervals + 1)
    x = np.interp(positions, distances, points[:, 0])
    y = np.interp(positions, distances, points[:, 1])

    curve = np.column_stack((x, y))
    # Lissage gaussien
    curve = gaussian_filter1d(curve, sigma=1.5, axis=0, mode="nearest")
    return curve, length / intervals
