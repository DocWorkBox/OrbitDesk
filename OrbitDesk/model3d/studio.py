"""Background studio and turntable stills for a locally built OrbitDesk GLB.

Run inside Blender 4.5+. Pass --input, --output and optional --save-blend
arguments after Blender's double dash. All light cards are native area lights.
"""
import argparse
import math
from pathlib import Path
import sys
import bpy
from mathutils import Vector

D = 0.092/652
CM = .01
VIEWS = {
    # azimuth, elevation, shield closure, focal target height, view height, projection
    "front": (0.,0.,0.,326.,800.,'ORTHO'),
    "hero": (33.,8.,.0,325.,774.,'PERSP'),
    "cover": (-31.,4.4,1.,316.,755.,'PERSP'),
    "right": (90.,0.,0.,326.,781.,'ORTHO'),
    "open": (-22.,10.,0.,326.,780.,'PERSP'),
    "closed": (17.,11.,1.,316.,756.,'PERSP'),
    "half": (54.,5.8,.5,325.,788.,'PERSP'),
    "rear": (145.,10.,0.,321.,779.,'PERSP'),
    "left": (-90.,0.,1.,326.,781.,'ORTHO'),
    "back": (180.,6.,0.,325.,761.,'PERSP'),
    "top": (0.,89.999,.49,343.,574.,'ORTHO'),
    "base": (0.,-89.999,.0,235.,557.,'ORTHO'),
    "detail": (-52.,-3.,.0,134.,407.,'PERSP'),
    "hinge": (86.,9.,.21,438.,494.,'PERSP'),
    "keys": (-61.,2.,.59,156.,310.,'PERSP'),
    "socket": (197.,-6.,0.,151.,414.,'PERSP'),
    "textile": (35.,-12.,0.,53.,148.,'PERSP'),
}


def cli():
    p=argparse.ArgumentParser()
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--save-blend',type=Path)
    p.add_argument('--views',nargs='*',choices=list(VIEWS),default=['hero'])
    p.add_argument('--size',default=1200,type=int)
    p.add_argument('--samples',default=64,type=int)
    p.add_argument('--transparent',action='store_true')
    p.add_argument('--studio',choices=('dark','light'),default='dark')
    p.add_argument('--prefix',default='')
    p.add_argument('--cpu',action='store_true')
    p.add_argument('--check-travel',action='store_true',help='check the moving parts at one-degree intervals')
    return p.parse_args(sys.argv[sys.argv.index('--')+1:])


def aim(obj,target):
    obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()


def light(name,coords,look_at,width,height,power,color):
    data=bpy.data.lights.new(name,'AREA')
    data.shape='RECTANGLE'
    data.size=width*CM
    data.size_y=height*CM
    data.energy=power*(.58 if args.studio=='dark' else .522)
    data.color=color
    obj=bpy.data.objects.new(name,data)
    obj.location=Vector(coords)*CM
    studio.objects.link(obj)
    aim(obj,Vector(look_at)*CM)
    return obj


def set_device(cpu):
    scene.render.engine='CYCLES'
    scene.cycles.device='CPU'
    prefs=bpy.context.preferences.addons['cycles'].preferences
    for backend in (() if cpu else ('OPTIX','CUDA','HIP','METAL','ONEAPI')):
        try:
            prefs.compute_device_type=backend
            prefs.refresh_devices()
            if not any(s.type==backend for s in prefs.devices):continue
            for s in prefs.devices:s.use=s.type==backend
            scene.cycles.device='GPU'
            print("Using",backend,flush=True)
            break
        except (TypeError,RuntimeError):
            pass
    scene.cycles.samples=args.samples
    scene.cycles.use_denoising=True
    scene.cycles.use_adaptive_sampling=True
    scene.cycles.adaptive_threshold=.019
    scene.cycles.max_bounces=14
    scene.cycles.transparent_max_bounces=14
    scene.cycles.transmission_bounces=10
    scene.cycles.glossy_bounces=4
    scene.cycles.diffuse_bounces=3
    scene.cycles.caustics_reflective=False
    scene.cycles.caustics_refractive=False
    scene.cycles.sample_clamp_indirect=4.


def glass(name,rough,ior,strength):
    mat=bpy.data.materials[name]
    tree=mat.node_tree
    tree.nodes.clear()
    def add(kind,x,y):
        node=tree.nodes.new('ShaderNode'+kind)
        node.location=x,y
        return node
    out=add('OutputMaterial',550,170)
    p=add('BsdfPrincipled',-357,-162)
    p.inputs['Base Color'].default_value=(.981,.99,1.,1.)
    p.inputs['Transmission Weight'].default_value=1.
    p.inputs['Roughness'].default_value=rough
    p.inputs['IOR'].default_value=ior
    t=add('BsdfTransparent',-121,197)
    path=add('LightPath',-632,551)
    mix=add('MixShader',115,30)
    mix.inputs[0].default_value=strength
    if name in {'DisplayGlass','VisorRim'}:
        tree.links.new(t.outputs[0],mix.inputs[1])
    else:
        # Both branches refract identically, so text behind the curved
        # shield remains single even at oblique viewing angles.
        r=add('BsdfRefraction',-358,267)
        r.inputs['IOR'].default_value=ior
        r.inputs['Roughness'].default_value=rough
        r.inputs['Color'].default_value=(.995,.998,1.,1.)
        tree.links.new(r.outputs[0],mix.inputs[1])
    tree.links.new(p.outputs[0],mix.inputs[2])
    shadow=add('MixShader',336,170)
    tree.links.new(path.outputs["Is Shadow Ray"],shadow.inputs[0])
    tree.links.new(mix.outputs[0],shadow.inputs[1])
    tree.links.new(t.outputs[0],shadow.inputs[2])
    tree.links.new(shadow.outputs[0],out.inputs['Surface'])


def shader(name):
    return next(n for n in bpy.data.materials[name].node_tree.nodes if n.type=='BSDF_PRINCIPLED')


def setup_product(src):
    bpy.ops.import_scene.gltf(filepath=str(src.resolve()),merge_vertices=False)
    for o in bpy.data.objects:
        if o.type=='EMPTY':
            o.empty_display_size=.002
        if o.type=='MESH':
            o.data.polygons.foreach_set('use_smooth',[True]*len(o.data.polygons))
    hinge=bpy.data.objects['VisorPivot']
    if hinge.animation_data:hinge.animation_data_clear()
    hinge.rotation_mode='XYZ'
    hinge.rotation_euler=(0.,0.,0.)
    display=bpy.data.materials['Display']
    tree=display.node_tree
    head=shader("Display")
    color=head.inputs['Base Color']
    for link in list(color.links):tree.links.remove(link)
    color.default_value=(.0013,.0014,.002,1)
    head.inputs['Emission Strength'].default_value=2.42
    head.inputs['Roughness'].default_value=.34
    head.inputs['Specular IOR Level'].default_value=.14
    tex=head.inputs['Emission Color'].links[0].from_node
    tex.name='DisplayImage'
    tex.label="Replace with a local display image or image sequence"
    glass('VisorGlass',.036,1.55,.48)
    glass('VisorRim',.138,1.556,.784)
    glass('Bushing',.105,1.556,.89)
    glass('DisplayGlass',.074,1.277,.31)
    shader('SpeakerWeave').inputs["Sheen Weight"].default_value=.087
    shader('SpeakerWeave').inputs["Specular IOR Level"].default_value=.28
    shader('Ink').inputs['Specular IOR Level'].default_value=.105
    shader("BodyPaint").inputs["Specular IOR Level"].default_value=.39
    silver=bpy.data.objects['OrbitDesk'].get('finish')=='silver'
    body=.639 if silver else .0802
    bpy.data.materials['BodyPaint'].diffuse_color=(body,body,body*1.032,1.)
    bpy.data.materials['Display'].diffuse_color=(.001,.001,.002,1.)
    bpy.data.materials['SpeakerWeave'].diffuse_color=(.027,.028,.031,1.)
    for name,alpha in [('DisplayGlass',.02),('VisorGlass',.058),('VisorRim',.31),('Bushing',.46)]:
        m=bpy.data.materials[name]
        m.diffuse_color=(.001,.001,.002,alpha) if name=='DisplayGlass' else (.644,.761,.83,alpha)
        m.surface_render_method='BLENDED'

    bpy.ops.file.pack_all()
    return hinge


def verify_travel(hinge):
    from mathutils.bvhtree import BVHTree

    def tree(obj):
        matrix=obj.matrix_world
        return BVHTree.FromPolygons(
            [matrix @ v.co for v in obj.data.vertices],
            [p.vertices for p in obj.data.polygons],all_triangles=True)

    bpy.context.view_layer.update()
    head=bpy.data.objects['Head']
    assembled={o.name:tree(o) for o in head.children if o.type=='MESH'}
    initial=hinge.rotation_euler.x
    try:
        for degrees in range(91):
            hinge.rotation_euler.x=math.radians(degrees)
            bpy.context.view_layer.update()
            for moving in hinge.children:
                hull=tree(moving)
                for name,static in assembled.items():
                    if hull.overlap(static):
                        raise ValueError(f"Intersection at {degrees} degrees between {moving.name} and {name}")
    finally:
        hinge.rotation_euler.x=initial
        bpy.context.view_layer.update()
    print(f"Checked 91 hinge poses against {len(assembled)} fixed head parts.",flush=True)


def native_controls():
    # Store the clip as a reusable Action without binding it to the hinge.
    # A muted NLA track can still restore the rest pose during evaluation.
    scene.frame_start=1
    scene.frame_end=91
    scene.render.fps=30
    hinge.lock_rotation=(False,True,True)
    hinge.lock_location=(True,True,True)
    hinge.lock_scale=(True,True,True)
    limit=hinge.constraints.new('LIMIT_ROTATION')
    limit.name='Visor travel'
    limit.owner_space='LOCAL'
    limit.use_limit_x=True
    limit.min_x=0.
    limit.max_x=math.pi/2
    limit.use_transform_limit=True
    for frame,value in ((1,0.),(7,0.),(35,math.pi/2),(57,math.pi/2),(85,0.),(91,0.)):
        hinge.rotation_euler.x=value
        hinge.keyframe_insert(data_path='rotation_euler',index=0,frame=frame,group='Visor hinge')
    data=hinge.animation_data
    action=data.action
    action.name='Visor travel in 3 seconds'
    action.use_fake_user=True
    hinge.animation_data_clear()
    hinge.rotation_euler.x=0.
    # Workbench otherwise shows the raw metal/normal maps and a dark face.
    # The empty active slot asks Workbench to fall back to the material colour.
    for name in ('BodyPaint','HingeMetal','SpeakerWeave'):
        tree=bpy.data.materials[name].node_tree
        slot=tree.nodes.new('ShaderNodeTexImage')
        slot.name='WorkbenchTint'
        slot.label='Use material colour in Solid view'
        slot.hide=True
        slot.location=(-840,-740)
        tree.nodes.active=slot
    display=bpy.data.materials['Display'].node_tree
    display.nodes.active=display.nodes['DisplayImage']
    bpy.data.materials['Porcelain cyclorama'].diffuse_color=(.061,.069,.087,1.)
    scene.display.shading.color_type='TEXTURE'
    scene.display.shading.studio_light='paint.sl'
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type!='VIEW_3D':continue
            view=area.spaces.active
            view.clip_start=.0001
            view.clip_end=2.0
            view.region_3d.view_distance=.171
            view.region_3d.view_location=(0.,0.,326.*D)
            view.region_3d.view_rotation=cam.rotation_euler.to_quaternion()
            view.region_3d.view_perspective='PERSP'
            view.overlay.show_overlays=False
            view.shading.color_type='TEXTURE'
            if view.shading.type=='SOLID' and view.shading.light=='STUDIO':
                view.shading.studio_light='paint.sl'
            view.shading.show_cavity=True
    scene.unit_settings.system='METRIC'
    scene.unit_settings.length_unit='MILLIMETERS'
    scene.render.resolution_x=scene.render.resolution_y=2400
    scene.cycles.samples=max(scene.cycles.samples,128)
    scene.render.filepath='//renders/OrbitDesk-'


def build_studio():
    scene.world=bpy.data.worlds.new('Soft ambient')
    scene.world.use_nodes=True
    dark=args.studio=='dark'
    background=(.018,.021,.028,1.) if dark else (.86,.888,.92,1.)
    world=scene.world.node_tree
    bg=world.nodes.get('Background')
    bg.inputs[0].default_value=(.842,.86,.905,1.)
    bg.inputs[1].default_value=.126 if dark else .23
    sky=world.nodes.new('ShaderNodeBackground')
    sky.inputs[0].default_value=background
    visible=world.nodes.new('ShaderNodeLightPath')
    mix=world.nodes.new('ShaderNodeMixShader')
    world.links.new(visible.outputs['Is Camera Ray'],mix.inputs[0])
    world.links.new(bg.outputs[0],mix.inputs[1])
    world.links.new(sky.outputs[0],mix.inputs[2])
    world.links.new(mix.outputs[0],world.nodes.get('World Output').inputs[0])
    light("Silk key",(-12.,-9.,17.),(0.,0.,5.),8.,13.,1.05,(1.,.975,.94))
    light("Vertical strip",(13.,-3.,10.3),(0.,0.,5.),2.,12.,.275,(.886,.947,1.))
    fill=light("Broad fill",(8.,-19.,8.),(0.,0.,4.),17.,21.,.56,(.998,.998,1.))
    fill.visible_glossy=False
    fill.visible_transmission=False
    light("Top diffuser",(-1.,4.,24.),(0.,0.,4.),11.,8.,.69,(1.,.98,.961))
    light("Cool edge",(4.,12.,12.),(0.,0.,5.),6.5,11.,.64,(.81,.891,1.))
    light("Warm edge",(-10.,10.,10.),(0.,0.,4.),2.4,10.,.227,(1.,.962,.914))
    low=light('Low fill',(2.,-15.,2.2),(0.,0.,1.),20.,3.5,.24,(.96,.974,1.))
    low.visible_glossy=False
    low.visible_transmission=False
    light('Underside bounce',(-4.,-6.,-9.),(0.,0.,0.),14.,14.,.972,(1.,.993,.98))

    mat=bpy.data.materials.new('Porcelain cyclorama')
    mat.use_nodes=True
    p=mat.node_tree.nodes.get('Principled BSDF')
    p.inputs['Base Color'].default_value=(.018,.021,.028,1.) if dark else (.734,.761,.809,1.)
    p.inputs['Roughness'].default_value=.77
    p.inputs['Specular IOR Level'].default_value=.193
    tree=mat.node_tree
    pos=tree.nodes.new('ShaderNodeNewGeometry')
    pos.location=(-940,422)
    length=tree.nodes.new('ShaderNodeVectorMath')
    length.operation='LENGTH'
    length.location=(-730,422)
    blend=tree.nodes.new('ShaderNodeMapRange')
    blend.interpolation_type='SMOOTHERSTEP'
    blend.inputs['From Min'].default_value=.028
    blend.inputs['From Max'].default_value=.14
    blend.location=(-550,422)
    tree.links.new(pos.outputs['Position'],length.inputs[0])
    tree.links.new(length.outputs['Value'],blend.inputs['Value'])
    flat=tree.nodes.new('ShaderNodeEmission')
    flat.location=(-235,422)
    flat.inputs[0].default_value=background
    combiner=tree.nodes.new('ShaderNodeMixShader')
    combiner.location=(80,277)
    tree.links.new(blend.outputs['Result'],combiner.inputs[0])
    tree.links.new(p.outputs[0],combiner.inputs[1])
    tree.links.new(flat.outputs[0],combiner.inputs[2])
    tree.links.new(combiner.outputs[0],tree.nodes.get('Material Output').inputs[0])
    bpy.ops.mesh.primitive_plane_add(size=10.,location=(0,0,-.00001))
    floor=bpy.context.object
    floor.name='StudioFloor'
    floor.data.materials.append(mat)
    for c in list(floor.users_collection):c.objects.unlink(floor)
    studio.objects.link(floor)
    data=bpy.data.cameras.new('Product Lens')
    data.clip_start=.001
    data.clip_end=15.
    data.lens=125.
    cam=bpy.data.objects.new('StudioCamera',data)
    studio.objects.link(cam)
    scene.camera=cam
    return cam,floor


def set_view(name):
    az,elev,closed,height,frame,mode=VIEWS[name]
    az=math.radians(az)
    el=math.radians(elev)
    cam.data.type=mode
    cam.data.ortho_scale=frame*D
    target=Vector((0.,0.,height*D))
    orbit=Vector((math.sin(az)*math.cos(el),-math.cos(az)*math.cos(el),math.sin(el)))
    distance=frame*D*cam.data.lens/cam.data.sensor_width
    cam.location=target+orbit*distance
    aim(cam,target)
    hinge.rotation_euler.x=closed*math.pi*.5
    floor.hide_render=args.transparent or elev<1.6
    scene.render.film_transparent=args.transparent
    scene.cycles.film_transparent_glass=args.transparent
    scene.render.filepath=str((args.output/(args.prefix+name+'.png')).resolve())


if __name__=='__main__':
    args=cli()
    args.output.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    set_device(args.cpu)
    scene.render.resolution_x=scene.render.resolution_y=args.size
    scene.render.resolution_percentage=100
    scene.render.image_settings.file_format="PNG"
    scene.render.image_settings.color_mode='RGBA'
    scene.render.image_settings.color_depth='8'
    scene.render.use_file_extension=True
    scene.render.use_persistent_data=True
    scene.view_settings.view_transform='Khronos PBR Neutral'
    scene.view_settings.exposure=-.055
    hinge=setup_product(args.input)
    if args.check_travel:verify_travel(hinge)
    studio=bpy.data.collections.new('Photo Studio')
    scene.collection.children.link(studio)
    cam,floor=build_studio()
    set_view('hero')
    bpy.ops.object.select_all(action='DESELECT')
    hinge.select_set(True)
    bpy.context.view_layer.objects.active=hinge
    if args.save_blend:
        args.save_blend.parent.mkdir(parents=True,exist_ok=True)
        native_controls()
        scene.render.use_persistent_data=False
        bpy.context.preferences.filepaths.save_version=0
        bpy.ops.wm.save_as_mainfile(filepath=str(args.save_blend.resolve()),compress=True)
        scene.render.resolution_x=scene.render.resolution_y=args.size
        scene.cycles.samples=args.samples
        scene.render.use_persistent_data=True
    for name in args.views:
        set_view(name)
        bpy.ops.render.render(write_still=True)

