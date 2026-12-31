"""Keep the Manufacture view aligned with single-flat-pattern milling setups."""
import math
import threading
import time
import traceback

import adsk.cam
import adsk.core
import adsk.fusion

EVENT = 'FlatPatternSync.b311134a457c4f26bd8c6a197f6c6e63'
app = event = listener = thread = halt = pending = None
last = None


def flat_model(setup):
    """Ignore mixed setups, ordinary solids and non-milling operations."""
    if setup.operationType != adsk.cam.OperationTypes.MillingOperation:
        return None
    models = setup.models
    if len(models) != 1 or not isinstance(models[0], adsk.fusion.Occurrence):
        return None
    model = models[0]
    if model.component.parentDesign.productType == 'FlatPatternProductType':
        return model
    return None


def stock_frame(setup, model):
    """Return the WCS, three size estimates in cm and a world-space center."""
    m = setup.workCoordinateSystem.asArray()
    axes = [(m[i], m[i+4], m[i+8]) for i in range(3)]
    if setup.stockMode == adsk.cam.SetupStockModes.FixedBoxStock:
        def param(name):
            entry = setup.parameters.itemByName(name)
            return entry.value.value if entry else None

        if param('wcs_origin_mode') == 'stockPoint' and param('wcs_origin_boxPoint') == 'bottom 1':
            dims = [param('job_stockFixed' + axis) for axis in 'XYZ']
            if all(v and v > 0 for v in dims):
                # CAM matrix translation is in mm. Camera and lengths use cm.
                center = tuple(m[4*i+3]/10 + sum(axis[i]*v/2 for axis, v in zip(axes, dims))
                               for i in range(3))
                return (m, *dims, center)

    # For other origins and stock types, fit the model's world-space bounds.
    box = model.boundingBox
    lo, hi = box.minPoint.asArray(), box.maxPoint.asArray()
    center = tuple((a+b)/2 for a,b in zip(lo, hi))
    spans = tuple(b-a for a,b in zip(lo, hi))
    sizes = [sum(abs(k)*length for k,length in zip(axis,spans)) for axis in axes]
    return (m, *sizes, center)


# Give the camera time to settle between the Y orbit and the final framing.
TURN_SECONDS = 4.0       # 180 degrees
FINISH_SECONDS = 2.25   # 90 degrees
UPRIGHT_HOLD = 0.22
FRAME_TIME = 1 / 60
MAX_FRAME_STEP = 1 / 36
motion = None


def eased(t):
    # Cosine velocity ramps over the first and last quarter of the move.
    # Cruise between them so a long turn never races through its midpoint.
    ramp = 0.25
    if t >= 1:
        return 1.0
    if t > 1-ramp:
        return 1-eased(1-t)
    if t < ramp:
        return (t - ramp/math.pi*math.sin(math.pi*t/ramp))/(2*(1-ramp))
    return (t-ramp/2)/(1-ramp)


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def unit(v):
    length = math.sqrt(dot(v, v))
    return tuple(x/length for x in v)


def rotate(v, axis, angle):
    # Rotate both the eye and the screen up vector along the same circular arc.
    c, s = math.cos(angle), math.sin(angle)
    axial = dot(axis, v)*(1-c)
    return tuple(a*c + b*s + k*axial for a,b,k in zip(v, cross(axis, v), axis))


def y_alignment(x, y, z, back, up):
    right = cross(up, back)
    rz, uz = dot(right, z), dot(up, z)
    if uz > 1e-6 and abs(rz) < 1e-6*uz:
        return 0.0, 0.0
    # After a Y turn, the horizontal projection of Z is rz*cos(a)-rx*sin(a).
    rx, ux = dot(right, x), dot(up, x)
    angle = math.atan2(rz, rx)
    vertical = uz*math.cos(angle) - ux*math.sin(angle)
    if math.hypot(rx, rz) < 1e-7 or abs(vertical) < 1e-5:
        # Avoid looking straight down Z in an axial starting view.
        angle = math.atan2(-ux, uz) if math.hypot(ux, uz)>1e-7 else 0.0
        if abs(dot(rotate(back,y,angle),z)) > 0.999999:
            angle += math.pi/2
    elif vertical < 0:
        angle += math.pi
    angle = math.remainder(angle, math.tau)
    if abs(abs(angle)-math.pi) < 1e-7:
        angle = math.pi
    # Only axial views need a residual roll. Ease it in, never flip at the end.
    roll = math.atan2(-dot(rotate(right,y,angle),z), dot(rotate(up,y,angle),z))
    return angle, roll


class Motion:
    def __init__(self, vp, setup, models, active_path, frame, doc):
        m, w, h, t, self.center = frame
        self.x, self.y, self.z = [(m[i],m[i+4],m[i+8]) for i in range(3)]
        self.setup = setup
        self.document = doc
        self.key = (doc.creationId, setup.operationId)
        camera = vp.camera
        self.pivot = camera.target.asArray()
        delta = camera.target.vectorTo(camera.eye)
        self.radius = delta.length
        self.back = unit(delta.asArray())
        self.up = unit(cross(self.back, cross(camera.upVector.asArray(), self.back)))
        self.angle, self.roll = y_alignment(self.x, self.y, self.z, self.back, self.up)
        self.turning = abs(self.angle) + abs(self.roll) > 1e-6
        self.distance = 2*max(w,h,t)
        self.extents = (1.12*(w+h)/math.sqrt(2), 1.12*(w+h+2*t)/math.sqrt(6))
        if camera.cameraType == adsk.core.CameraTypes.OrthographicCameraType:
            _, width, height = camera.getExtents()
        else:
            height = 2*self.radius*math.tan(camera.perspectiveAngle/2)
            width = height * vp.width/max(vp.height,1)
        self.start_size = (width,height)
        aligned = rotate(self.back, self.y, self.angle)
        self.azimuth = math.atan2(dot(aligned,self.y), dot(aligned,self.x))
        self.elevation = math.asin(max(-1.0,min(1.0,dot(aligned,self.z))))
        self.sweep = math.remainder(-math.pi/4-self.azimuth, math.tau)
        self.turn_time = max(1.2, TURN_SECONDS * math.hypot(self.angle,self.roll)/math.pi)
        tilt = math.asin(1/math.sqrt(3)) - self.elevation
        self.finish_time = max(FINISH_SECONDS, FINISH_SECONDS*math.hypot(self.sweep,tilt)/(math.pi/2))
        # Switch visibility once, before moving. Keep the same pattern through both stages.
        for path, model in models.items():
            visible = path == active_path
            if model.isLightBulbOn != visible:
                model.isLightBulbOn = visible
        self.previous = None
        self.elapsed = 0.0
        self.hold_until = 0.0

    def step(self, vp):
        now = time.perf_counter()
        if now < self.hold_until:
            return False
        # A delayed redraw should lengthen the move instead of skipping angles.
        if self.previous is not None:
            self.elapsed += min(now-self.previous, MAX_FRAME_STEP)
        self.previous = now
        duration = self.turn_time if self.turning else self.finish_time
        t = min(1.0, self.elapsed/duration)
        f = eased(t)
        camera = vp.camera
        camera.isSmoothTransition = False
        if self.turning:
            back = rotate(self.back, self.y, f*self.angle)
            up = rotate(rotate(self.up, self.y, f*self.angle), back, f*self.roll)
            target, distance = self.pivot, self.radius
        else:
            # Keep Z vertical during the orbit, pan and zoom into the new setup.
            az = self.azimuth + self.sweep*f
            el = self.elevation + (math.asin(1/math.sqrt(3))-self.elevation)*f
            ca, sa, ce, se = math.cos(az), math.sin(az), math.cos(el), math.sin(el)
            back = tuple((x*ca+y*sa)*ce+z*se for x,y,z in zip(self.x,self.y,self.z))
            up = self.z
            target = tuple(a+(b-a)*f for a,b in zip(self.pivot,self.center))
            distance = self.radius*(self.distance/self.radius)**f
            camera.cameraType = adsk.core.CameraTypes.OrthographicCameraType
        camera.target = adsk.core.Point3D.create(*target)
        camera.eye = adsk.core.Point3D.create(*[a+distance*b for a,b in zip(target,back)])
        camera.upVector = adsk.core.Vector3D.create(*up)
        if not self.turning:
            camera.setExtents(*[a*(b/a)**f for a,b in zip(self.start_size,self.extents)])
        vp.camera = camera
        vp.refresh()
        if t < 1:
            return False
        if self.turning:
            self.turning = False
            self.previous = None
            self.elapsed = 0.0
            self.hold_until = time.perf_counter() + UPRIGHT_HOLD
            return False
        return True


def sync():
    global last, motion
    doc = app.activeDocument
    ui = app.userInterface
    if not doc or not ui.activeWorkspace or ui.activeWorkspace.id != 'CAMEnvironment':
        last = motion = None
        return
    if ui.activeCommand != 'SelectCommand':
        if motion:
            last = motion.key
            motion = None
        return
    vp = app.activeViewport
    if motion:
        if (motion.setup.isValid and motion.setup.isActive and
                motion.document == doc and vp):
            if motion.step(vp):
                last = motion.key
                motion = None
            return
        last = motion = None
    cam = adsk.cam.CAM.cast(app.activeProduct)
    if not cam or not vp:
        return
    setup = next((s for s in cam.setups if s.isActive), None)
    if not setup:
        last = None
        return
    key = (doc.creationId, setup.operationId)
    if key == last:
        return
    active = flat_model(setup)
    if active is None:
        last = key
        return
    # Deduplicate shared models so a second setup cannot hide the active sheet.
    models = {}
    for candidate in cam.setups:
        model = flat_model(candidate)
        if model is not None:
            models[model.fullPathName] = model
    frame = stock_frame(setup, active)
    if min(frame[1:3]) <= 0:
        return
    motion = Motion(vp, setup, models, active.fullPathName, frame, doc)
    motion.step(vp)


class Refresh(adsk.core.CustomEventHandler):
    def __init__(self):
        super().__init__()
        self.error = None

    def notify(self, args):
        global motion
        try:
            if not halt.is_set():
                sync()
            self.error = None
        except Exception:
            motion = None
            message = traceback.format_exc()
            if self.error != message:
                app.log('FlatPatternSync: ' + message)
                self.error = message
        finally:
            pending.set()


def tick(application, stopped, ready):
    # Schedule one frame at a time. Only the Fusion main thread touches the model.
    while not stopped.is_set():
        start = time.perf_counter()
        ready.clear()
        # Wait for the handler itself. Fusion can return False even for a delivered event.
        application.fireCustomEvent(EVENT)
        if not ready.wait(0.5):
            continue
        delay = FRAME_TIME if motion else 0.25
        stopped.wait(max(0, delay-(time.perf_counter()-start)))


def run(context):
    global app, event, listener, thread, halt, pending, last, motion
    app = adsk.core.Application.get()
    last = motion = None
    halt = threading.Event()
    pending = threading.Event()
    event = app.registerCustomEvent(EVENT)
    listener = Refresh()
    if not event or not event.add(listener):
        raise RuntimeError('Could not register FlatPatternSync refresh')
    thread = threading.Thread(target=tick, args=(app, halt, pending), daemon=True)
    thread.start()


def stop(context):
    global last, thread, motion
    if halt:
        halt.set()
        pending.set()
    if thread and thread.is_alive():
        thread.join(timeout=1)
    if event and listener:
        event.remove(listener)
        app.unregisterCustomEvent(EVENT)
    thread = None
    last = motion = None
