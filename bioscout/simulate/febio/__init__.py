"""FEBio finite-element contact on OpenSim models (``bioscout simulate febio``).

    geometry.py      osim2febio: an .osim's Geometry -> watertight, remeshed,
                     tet-meshed parts in geometry_febio/ (`bioscout model febio-geometry`)
    knee_contact.py  TKA tibiofemoral contact: place the femoral component at the IK
                     pose, seat it, load it with a knee force, solve, post-process
    stage.py         the session stage: per trial -> <iteration>/<trial>/febio/

Needs FEBio Studio's febio4 (found under C:/Program Files/FEBio*/bin automatically)
and pyvista, pymeshfix, gpytoolbox, tetgen. Nothing imported eagerly.
"""
