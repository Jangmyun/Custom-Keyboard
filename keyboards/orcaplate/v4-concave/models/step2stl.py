"""STEP → STL (OpenCascade). 사용: python step2stl.py in.step out.stl"""
import sys

from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.StlAPI import StlAPI_Writer

r = STEPControl_Reader()
assert r.ReadFile(sys.argv[1]) == IFSelect_RetDone
r.TransferRoots()
shape = r.OneShape()
BRepMesh_IncrementalMesh(shape, 0.05, False, 0.3, True)
w = StlAPI_Writer()
w.ASCIIMode = False
assert w.Write(shape, sys.argv[2])
print("ok", sys.argv[2])
