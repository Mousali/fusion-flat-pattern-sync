"""Offline checks for camera motion and setup selection. No Fusion install required."""
import importlib.util
import math
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as Obj
import unittest
from unittest.mock import patch


def load_addin():
    package = ModuleType("adsk")
    package.cam = Obj(OperationTypes=Obj(MillingOperation=0),
                      SetupStockModes=Obj(FixedBoxStock=0))
    package.core = Obj(CustomEventHandler=object)
    package.fusion = Obj(Occurrence=type("Occurrence", (object,), {}))
    modules = {"adsk": package, "adsk.core": package.core,
               "adsk.fusion": package.fusion, "adsk.cam": package.cam}
    path = Path(__file__).resolve().parents[1] / "FlatPatternSync" / "FlatPatternSync.py"
    spec = importlib.util.spec_from_file_location("FlatPatternSync", path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


sync = load_addin()
X, Y, Z = (1., 0., 0.), (0., 1., 0.), (0., 0., 1.)


class CameraTests(unittest.TestCase):
    def test_y_orbit_finishes_upright(self):
        for degrees in (-180, -103, -35, 0, 20, 90, 145, 180):
            with self.subTest(degrees=degrees):
                a = math.radians(degrees)
                back = sync.rotate(sync.unit((1., -1., 1.)), Y, a)
                up = sync.rotate(sync.unit((-1., 1., 2.)), Y, a)
                angle, roll = sync.y_alignment(X, Y, Z, back, up)
                self.assertAlmostEqual(abs(angle), abs(a))
                self.assertAlmostEqual(roll, 0)
                b = sync.rotate(back, Y, angle)
                u = sync.rotate(up, Y, angle)
                self.assertAlmostEqual(sync.dot(sync.cross(u, b), Z), 0)
                self.assertGreater(sync.dot(u, Z), 0)

    def test_axial_view_keeps_z_visible(self):
        angle, roll = sync.y_alignment(X, Y, Z, Z, Y)
        b = sync.rotate(Z, Y, angle)
        u = sync.rotate(sync.rotate(Y, Y, angle), b, roll)
        self.assertGreater(sync.dot(u, Z), 0.99)

    def test_turn_speed_and_endpoints(self):
        values = [sync.eased(i/240) for i in range(241)]
        self.assertEqual((values[0], values[-1]), (0, 1))
        self.assertEqual(sorted(values), values)
        self.assertLess(values[1], 0.0001)
        self.assertLess(max(b-a for a,b in zip(values, values[1:])) * 180, 1.01)
        for a, b in zip(values, reversed(values)):
            self.assertAlmostEqual(a + b, 1.0)


class SetupTests(unittest.TestCase):
    def test_only_one_flat_occurrence(self):
        flat = sync.adsk.fusion.Occurrence()
        flat.component = Obj(parentDesign=Obj(productType="FlatPatternProductType"))
        setup = Obj(operationType=0, models=[flat])
        self.assertIs(sync.flat_model(setup), flat)
        for models in ([], [flat, flat], [object()]):
            setup.models = models
            self.assertIsNone(sync.flat_model(setup))
        setup.models = [flat]
        setup.operationType = 1
        self.assertIsNone(sync.flat_model(setup))
        setup.operationType = 0
        flat.component.parentDesign.productType = "DesignProductType"
        self.assertIsNone(sync.flat_model(setup))

    def test_rotated_stock_and_model_fallback(self):
        matrix = (0, -1, 0, 100, 1, 0, 0, 200, 0, 0, 1, 30, 0, 0, 0, 1)
        values = dict(wcs_origin_mode="stockPoint", wcs_origin_boxPoint="bottom 1",
                      job_stockFixedX=10, job_stockFixedY=30, job_stockFixedZ=2)
        setup = Obj(stockMode=0, workCoordinateSystem=Obj(asArray=lambda: matrix),
                    parameters=Obj(itemByName=lambda k: Obj(value=Obj(value=values[k]))))
        self.assertEqual(sync.stock_frame(setup, None)[1:], (10, 30, 2, (-5, 25, 4)))
        model = Obj(boundingBox=Obj(minPoint=Obj(asArray=lambda: (2, 3, 0)),
                                   maxPoint=Obj(asArray=lambda: (8, 7, 1))))
        values["wcs_origin_boxPoint"] = "top center"
        self.assertEqual(sync.stock_frame(setup, model)[1:], (4, 6, 1, (5, 5, 0.5)))
        setup.stockMode = 1
        self.assertEqual(sync.stock_frame(setup, model)[1:], (4, 6, 1, (5, 5, 0.5)))
