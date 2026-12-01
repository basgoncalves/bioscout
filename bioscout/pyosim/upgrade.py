"""Upgrade an OpenSim 3.x model file (Version < 40000: joints inside the bodies, no <JointSet>) to the
OpenSim 4.x layout pyosim reads -- plain XML, no OpenSim import (pyosim never uses OpenSim).

What changes (the same edits OpenSim 4's own file updater makes):
  * Body: <Joint> moves to <Model><JointSet>; parent/child offsets (location_in_parent/orientation_in_parent,
    location/orientation) become PhysicalOffsetFrames <parent>_offset / <child>_offset; the joint's
    <CoordinateSet> becomes <coordinates>; inertia_xx..yz -> <inertia>; VisibleObject -> attached_geometry.
  * the "ground" body leaves the BodySet and becomes <Ground name="ground">.
  * Marker <body>, PathPoint <body>, ContactGeometry <body_name> -> socket_parent_frame / socket_frame paths;
    ConditionalPathPoint <coordinate> and MovingPathPoint <x/y/z_coordinate> -> coordinate socket paths.
  * WeldConstraint / PointConstraint body_1/body_2 + offsets -> frames + socket_frame1/2 (or socket_body_1/2).
  * isDisabled -> isEnforced (constraints) / appliesForce (forces); <defaults> is dropped.

Use:  upgrade_model(path) -> path of '<name>_v4.osim' (written next to the original, reused if newer).
"""
import copy
import os
import xml.etree.ElementTree as ET

V4 = "40000"


def is_old(path_or_root):
    root = ET.parse(path_or_root).getroot() if isinstance(path_or_root, str) else path_or_root
    m = root.find("Model")
    return m is not None and m.find("JointSet") is None and any(
        b.find("Joint") is not None for b in m.iterfind("BodySet/objects/Body"))


def _t(el, tag, default=""):
    s = el.findtext(tag)
    return default if s is None else s.strip()


def _sub(parent, tag, text=None, **attrib):
    e = ET.SubElement(parent, tag, attrib)
    if text is not None:
        e.text = text
    return e


def _pop(el, tag):
    c = el.find(tag)
    if c is not None:
        el.remove(c)
    return c


def _nonzero(v):
    return any(abs(float(x)) > 0 for x in (v or "0").split())


class _Upgrader:
    def __init__(self, root, log=print):
        self.root, self.m, self.log = root, root.find("Model"), log
        self.bodies = set()
        self.coord_joint = {}         # coordinate -> joint name
        self.warn = []

    def frame(self, body):
        body = (body or "").strip()
        return "/ground" if body == "ground" else f"/bodyset/{body}"

    def coord(self, name):
        name = (name or "").strip()
        j = self.coord_joint.get(name)
        return f"/jointset/{j}/{name}" if j else name

    # ------------------------------------------------------------------ bodies + joints
    def bodies_joints(self):
        m = self.m
        bs = m.find("BodySet/objects")
        js_set = ET.Element("JointSet", name="jointset")
        js = _sub(js_set, "objects")
        ground = None
        for b in list(bs):
            if b.tag != "Body":
                continue
            name = b.get("name")
            jw = _pop(b, "Joint")
            if name == "ground":
                bs.remove(b)
                ground = b
                continue
            self.bodies.add(name)
            if jw is not None:
                for j in jw:
                    js.append(self.joint(j, name))
            self.body(b)
        # Ground right after the credits/units, before the BodySet (OpenSim 4 order)
        g = ET.Element("Ground", name="ground")
        if ground is not None:
            self.geometry(ground, g)
            w = ground.find("WrapObjectSet")
            if w is not None and len(w.findall("objects/*")):
                g.append(w)
        idx = list(m).index(m.find("BodySet"))
        m.insert(idx, g)
        m.insert(idx + 2, js_set)

    def body(self, b):
        ii = [_t(b, f"inertia_{k}", "0") for k in ("xx", "yy", "zz", "xy", "xz", "yz")]
        pos = None
        for k in ("xx", "yy", "zz", "xy", "xz", "yz"):
            e = b.find(f"inertia_{k}")
            if e is not None:
                pos = list(b).index(e) if pos is None else pos
                b.remove(e)
        if pos is not None:
            e = ET.Element("inertia"); e.text = " ".join(ii)
            b.insert(pos, e)
        self.geometry(b, b)

    def geometry(self, src, dst):
        vo = _pop(src, "VisibleObject")
        if vo is None:
            return
        files = (vo.findtext("geometry_files") or "").split()
        if not files:
            return
        sf = (vo.findtext("scale_factors") or "1 1 1").strip()
        ag = ET.Element("attached_geometry")
        for i, f in enumerate(files):
            mesh = _sub(ag, "Mesh", name=f"{src.get('name')}_geom_{i + 1}")
            _sub(mesh, "socket_frame", "..")
            _sub(mesh, "scale_factors", sf)
            _sub(mesh, "mesh_file", f)
        dst.append(ag)

    def joint(self, j, child):
        j = copy.deepcopy(j)
        if _t(j, "reverse", "false") == "true":
            raise NotImplementedError(f"joint {j.get('name')}: reversed 3.x joints are not upgraded")
        parent = _t(j, "parent_body")
        lp, op = _t(j, "location_in_parent", "0 0 0"), _t(j, "orientation_in_parent", "0 0 0")
        lc, oc = _t(j, "location", "0 0 0"), _t(j, "orientation", "0 0 0")
        for tag in ("parent_body", "location_in_parent", "orientation_in_parent", "location",
                    "orientation", "reverse"):
            _pop(j, tag)
        name = j.get("name")
        # coordinates
        cs = _pop(j, "CoordinateSet")
        coords = ET.Element("coordinates")
        for c in (cs.findall("objects/Coordinate") if cs is not None else []):
            _pop(c, "motion_type")
            coords.append(c)
            self.coord_joint[c.get("name")] = name
        # frames
        pf, cf = f"{parent}_offset", f"{child}_offset"
        frames = ET.Element("frames")
        for fn, body, loc, ori in ((pf, parent, lp, op), (cf, child, lc, oc)):
            f = _sub(frames, "PhysicalOffsetFrame", name=fn)
            _sub(f, "socket_parent", self.frame(body))
            _sub(f, "translation", loc)
            _sub(f, "orientation", ori)
        head = [_mk("socket_parent_frame", pf), _mk("socket_child_frame", cf), coords, frames]
        for i, e in enumerate(head):
            j.insert(i, e)
        return j

    # ------------------------------------------------------------------ the rest
    def constraints(self):
        for c in self.m.iterfind("ConstraintSet/objects/*"):
            d = _pop(c, "isDisabled")
            if d is not None and c.find("isEnforced") is None:
                c.insert(0, _mk("isEnforced", "false" if d.text.strip() == "true" else "true"))
            if c.tag in ("WeldConstraint", "PointConstraint", "PointOnLineConstraint", "ConstantDistanceConstraint"):
                self.two_body(c)
            if c.tag == "CoordinateCouplerConstraint":
                pass                                    # names are unchanged in 4.x
            elif c.tag not in ("WeldConstraint", "PointConstraint"):
                self.warn.append(f"constraint {c.get('name')} ({c.tag}) copied as is")

    def two_body(self, c):
        b1, b2 = _t(c, "body_1"), _t(c, "body_2")
        if not b1:
            return
        if c.tag == "WeldConstraint":
            frames = _mk("frames")
            for k, b in (("1", b1), ("2", b2)):
                f = _sub(frames, "PhysicalOffsetFrame", name=f"{b}_offset_{c.get('name')}_{k}")
                _sub(f, "socket_parent", self.frame(b))
                _sub(f, "translation", _t(c, f"location_body_{k}", "0 0 0"))
                _sub(f, "orientation", _t(c, f"orientation_body_{k}", "0 0 0"))
            for tag in ("body_1", "body_2", "location_body_1", "location_body_2",
                        "orientation_body_1", "orientation_body_2"):
                _pop(c, tag)
            c.append(_mk("socket_frame1", frames[0].get("name")))
            c.append(_mk("socket_frame2", frames[1].get("name")))
            c.append(frames)
        else:                                            # point constraints keep their point properties
            for k, b in (("1", b1), ("2", b2)):
                _pop(c, f"body_{k}")
                c.append(_mk(f"socket_body_{k}", self.frame(b)))
            if c.tag == "PointOnLineConstraint":
                for tag, new in (("line_body", "socket_line_body"), ("follower_body", "socket_follower_body")):
                    e = _pop(c, tag)
                    if e is not None:
                        c.append(_mk(new, self.frame(e.text)))

    def markers(self):
        for mk in self.m.iterfind("MarkerSet/objects/Marker"):
            b = _pop(mk, "body")
            _pop(mk, "fixed")
            if b is not None:
                mk.insert(0, _mk("socket_parent_frame", self.frame(b.text)))

    def forces(self):
        for f in self.m.iterfind("ForceSet/objects/*"):
            d = _pop(f, "isDisabled")
            if d is not None and f.find("appliesForce") is None:
                f.insert(0, _mk("appliesForce", "false" if d.text.strip() == "true" else "true"))
            if f.tag == "Thelen2003Muscle":            # 4.x: min_control >= minimum_activation (default 0.01)
                amin = float(_t(f, "minimum_activation", "0.01") or 0.01)
                mc = f.find("min_control")
                if mc is None or float(mc.text or 0) < amin:
                    if mc is None:
                        mc = _sub(f, "min_control")
                    mc.text = repr(amin)
            for g in f.iter("GeometryPath"):
                _pop(g, "VisibleObject")               # 4.x paths use <Appearance>
            for p in f.iter():
                if not p.tag.endswith("PathPoint"):
                    continue
                b = _pop(p, "body")
                if b is not None:
                    p.insert(0, _mk("socket_parent_frame", self.frame(b.text)))
                if p.tag == "ConditionalPathPoint":
                    c = _pop(p, "coordinate")
                    if c is not None:
                        p.append(_mk("socket_coordinate", self.coord(c.text)))
                if p.tag == "MovingPathPoint":
                    for ax in "xyz":
                        c = _pop(p, f"{ax}_coordinate")
                        if c is not None and (c.text or "").strip():
                            p.append(_mk(f"socket_{ax}_coordinate", self.coord(c.text)))
            if f.tag in ("BushingForce", "ExpressionBasedBushingForce", "PointToPointSpring", "ElasticFoundationForce",
                         "HuntCrossleyForce"):
                self.warn.append(f"force {f.get('name')} ({f.tag}) copied as is -- check it in OpenSim")

    def contacts(self):
        for g in self.m.iterfind("ContactGeometrySet/objects/*"):
            b = _pop(g, "body_name")
            if b is not None:
                g.insert(0, _mk("socket_frame", self.frame(b.text)))
            _pop(g, "VisibleObject")
            _pop(g, "display_preference")

    def wraps(self):
        for w in self.m.iter():                       # 4.x wrap objects use <Appearance>, not VisibleObject
            if w.tag.startswith("Wrap") and w.tag != "WrapObjectSet":
                _pop(w, "VisibleObject")
                _pop(w, "display_preference")

    def run(self):
        _pop(self.m, "defaults")
        self.wraps()
        self.bodies_joints()        # first: fills coord_joint for the coordinate sockets
        self.constraints()
        self.markers()
        self.forces()
        self.contacts()
        self.root.set("Version", V4)
        for w in self.warn:
            self.log(f"[pyosim upgrade] {w}")
        return self.root


def _mk(tag, text=None):
    e = ET.Element(tag)
    if text is not None:
        e.text = text
    return e


def upgrade_tree(root, log=print):
    """Upgrade a parsed 3.x OpenSimDocument root in place; returns it."""
    return _Upgrader(root, log).run()


def v4_path(path):
    stem, ext = os.path.splitext(path)
    return f"{stem}_v4{ext or '.osim'}"


def upgrade_model(path, out=None, force=False, log=print):
    """Write the 4.x copy of a 3.x .osim next to it (<name>_v4.osim) and return its path.
    A 4.x file is returned unchanged; an existing _v4 newer than the original is reused."""
    if not is_old(path):
        return path
    out = out or v4_path(path)
    if not force and os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(path):
        return out
    tree = ET.parse(path)
    upgrade_tree(tree.getroot(), log)
    ET.indent(tree, "\t")
    try:
        tree.write(out, encoding="UTF-8", xml_declaration=True)
    except PermissionError:                         # read-only model folder: keep the copy in the temp dir
        import tempfile
        out = os.path.join(tempfile.gettempdir(), os.path.basename(out))
        tree.write(out, encoding="UTF-8", xml_declaration=True)
    log(f"[pyosim] {os.path.basename(path)} is OpenSim 3.x -> upgraded to 4.x: {out}")
    return out
