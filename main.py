import math
import cv2
import numpy as np
import vision
import skeleton
import interface


def main():
    mm_per_pixel = None

    for dashboard in interface.frames():
        frame = interface.get_frame(dashboard)
        settings = interface.get_settings(dashboard)
        clicks = interface.get_clicks(dashboard)

        # Calibration
        if clicks is not None:

            point1, point2 = clicks
            pixels = math.dist(point1, point2)
            if pixels > 0:
                mm_per_pixel = settings["reference"] / pixels

        result = analyze(frame, settings, mm_per_pixel)
        interface.display(dashboard, result)


def analyze(frame, settings, mm_per_pixel=None):
    # Niveaux de gris
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    # Filtrage gaussien
    gray = cv2.GaussianBlur(gray, (5, 5), 0)

    # Seuillage
    threshold = settings["threshold"]
    mask = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV, 81, threshold)


    # Noyau
    size = settings["morph"]
    kernel = np.ones((size, size), np.uint8)

    # Ouverture
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    # Fermeture
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    # Séparation des câbles
    mask, labels, regions = vision.separate_cables(mask, settings["min_area"])
    cables = []

    for i, x, y, width, height in regions:
        rectangle = labels[y:y + height, x:x + width]
        shape = rectangle == i

        # Squelettisation
        points, _ = skeleton.cable_skeleton(shape)
        if points is None:
            continue
        points += [x, y]

        # Calcul des rayons
        window = settings["window_mm"]
        points, radii, note = vision.local_radii(points, mm_per_pixel, window)
        # Zones critiques
        minimum, status, critical_points = vision.check_radius( points, radii, mm_per_pixel, settings["limit_mm"])

        cables.append(dict(points=points,radii=radii,critical_points=critical_points, minimum=minimum, status=status, note=note))

    return vision.summary(mask, cables, mm_per_pixel)


if __name__ == "__main__":
    main()
