import unittest
from pathlib import Path

import cv2
import numpy as np

import main
import vision


class TestMesures(unittest.TestCase):
    def test_rayon_du_cercle(self):
        a, b, c = np.array([[0, 100], [100, 0], [200, 100]])
        self.assertAlmostEqual(vision.circle_radius(a, b, c), 100)

    def test_cable_rectiligne(self):
        a, b, c = np.array([[0, 10], [40, 10], [80, 10]])
        self.assertTrue(np.isinf(vision.circle_radius(a, b, c)))

    def test_alerte(self):
        points = np.array([[x, 0] for x in range(6)])
        rayons = np.array([45, 46, 55, 40, 41, 42])
        _, etat, zone = vision.check_radius(points, rayons, 0.2, 50)
        self.assertEqual(etat, "CRITICAL")
        np.testing.assert_array_equal(zone, points[3:])

    def test_mesure_isolee(self):
        points = np.array([[x, 0] for x in range(5)])
        rayons = np.array([60, 61, 35, 59, 61])
        minimum, etat, zone = vision.check_radius(points, rayons, 0.2, 50)
        self.assertEqual(minimum, 35)
        self.assertEqual(etat, "OK")
        self.assertEqual(len(zone), 0)


class TestImage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        chemin = Path(__file__).resolve().parents[1] / "exemples" / "deux-arcs.png"
        cls.image = cv2.imread(str(chemin))
        cls.reglages = dict(threshold=9, morph=3, min_area=180, window_mm=30,
                            limit_mm=50, reference=100)
        cls.echelle = 100 / 300  # 100 mm entre les deux repères

    def test_avant_calibration(self):
        resultat = main.analyze(self.image, self.reglages)
        self.assertEqual(resultat["status"], "UNCALIBRATED")
        self.assertTrue(np.isnan(resultat["minimum"]))

    def test_fond_uni(self):
        fond = np.full_like(self.image, 255)
        resultat = main.analyze(fond, self.reglages, self.echelle)
        self.assertEqual(resultat["status"], "NO_CABLE")

    def test_deux_arcs(self):
        resultat = main.analyze(self.image, self.reglages, self.echelle)
        self.assertEqual(resultat["status"], "CRITICAL")
        gauche, droite = sorted(resultat["cables"], key=lambda c: c["points"][:, 0].mean())
        self.assertEqual(gauche["status"], "CRITICAL")
        self.assertEqual(droite["status"], "OK")
        self.assertAlmostEqual(gauche["minimum"], 40, delta=4)
        self.assertAlmostEqual(droite["minimum"], 60, delta=6)


if __name__ == "__main__":
    unittest.main()
