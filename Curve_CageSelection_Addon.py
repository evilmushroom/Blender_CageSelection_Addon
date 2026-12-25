# --- Addon Info ---
# <pep8 compliant>
# flake8: noqa E501 Line too long

bl_info = {
    "name": "Graph Editor Scale Cage (v9 - Snap Release Fix)",
    "author": "Your Name (Adapted from AI)",
    "version": (0, 1, 10), # Version number not incremented for minor fix
    "blender": (3, 6, 0), # Requires Blender 3.6 or newer
    "location": "Graph Editor > Sidebar (N-Key) > Tool Tab > Scale Cage Tool Panel",
    "description": "Experimental scale cage with MMB move, mirror toggle, reset on release, and frame snapping.",
    "warning": "HIGHLY EXPERIMENTAL! Coordinate mapping errors likely cause residual movement/jumps. Use with extreme caution.",
    "doc_url": "",
    "category": "Animation",
}

# --- Imports ---
import math
import bpy
import gpu
from gpu_extras.batch import batch_for_shader
import mathutils
import blf
from bpy.props import BoolProperty
from bpy.types import AddonPreferences

# --- Addon Preferences ---
class ScaleCagePreferences(AddonPreferences):
    bl_idname = __name__ # Use the addon's module name

    use_center_pivot: BoolProperty(
        name="Mirror Mode (Center Pivot)",
        description="Scale relative to the center (Mirror Mode) instead of the opposite edge/corner",
        default=False,
    )
    snap_to_frames: BoolProperty(
        name="Snap Time to Frames",
        description="Snap the horizontal (Time) coordinate to whole frame numbers during transformation",
        default=False,
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "use_center_pivot")
        layout.prop(self, "snap_to_frames")

# --- Utility Functions (Unchanged) ---
def get_selected_fcurve_keyframes(context):
    selected_tuples = []; processed_kfs = set()
    active_obj = context.active_object
    if not active_obj or not active_obj.animation_data: return []
    area = context.area
    if not area or area.type != 'GRAPH_EDITOR': return []
    try: fcurves_to_check = context.selected_editable_fcurves
    except AttributeError: print("Warning: Could not access selected_editable_fcurves."); return []
    if not fcurves_to_check: pass # Might need more robust selection later

    for fcurve in fcurves_to_check:
        if not fcurve: continue
        try:
            for kf in fcurve.keyframe_points:
                if kf.select_control_point and kf not in processed_kfs:
                     selected_tuples.append((fcurve, kf)); processed_kfs.add(kf)
        except AttributeError: print(f"Warning: Could not access keyframe_points for fcurve {fcurve.data_path}")
    return selected_tuples

def get_display_factor(context, fcurve):
    """What the Graph Editor multiplies this curve's stored values by when drawing it.

    Euler angles are stored in radians but drawn in degrees (unless the scene is set
    to radians), so view2d coordinates and kf.co.y are in different units.
    """
    if context.scene.unit_settings.system_rotation == 'RADIANS': return 1.0
    struct_path, _, prop_name = fcurve.data_path.rpartition('.')
    action = fcurve.id_data
    for owner in bpy.data.user_map(subset={action})[action]:
        try:
            struct = owner.path_resolve(struct_path) if struct_path else owner
            unit = struct.bl_rna.properties[prop_name].unit
        except (ValueError, KeyError): continue
        return math.degrees(1.0) if unit == 'ROTATION' else 1.0
    return 1.0

def get_keyframe_bounds(selected_fcurve_keyframes, factors):
    """Bounds in Graph Editor view units (as drawn), not raw stored values."""
    if not selected_fcurve_keyframes: return None, None, None, None
    keyframes = [kf for fcurve, kf in selected_fcurve_keyframes if kf]
    valid_kfs = [kf for kf in keyframes if hasattr(kf, 'co')]
    if not valid_kfs: return None, None, None, None
    try:
        min_t = min(kf.co.x for kf in valid_kfs); max_t = max(kf.co.x for kf in valid_kfs)
        values = [kf.co.y * factors[fc] for fc, kf in selected_fcurve_keyframes]
        min_v = min(values); max_v = max(values)
        if min_t == max_t: max_t += 0.01
        if min_v == max_v: max_v += 0.01
        return min_t, max_t, min_v, max_v
    except Exception as e: print(f"Error calculating bounds: {e}"); return None, None, None, None

# --- Coordinate Conversion (Placeholder - LIKELY INACCURATE) ---
def graph_coords_to_view(context, time, value):
     region = context.region;
     if not region: return None
     try: return region.view2d.view_to_region(time, value, clip=False)
     except Exception: return None
def view_coords_to_graph(context, x, y):
    region = context.region;
    if not region: return None
    try: return region.view2d.region_to_view(x, y)
    except Exception: return None

# --- Drawing Handler (Unchanged) ---
shader_2d = gpu.shader.from_builtin('2D_UNIFORM_COLOR')
handle_points_tv_relative = {"BL": (0.0, 0.0), "BR": (1.0, 0.0), "TR": (1.0, 1.0), "TL": (0.0, 1.0), "BM": (0.5, 0.0), "TM": (0.5, 1.0), "LM": (0.0, 0.5), "RM": (1.0, 0.5)}
def draw_callback_px(context, cage_data):
    if not cage_data or not cage_data.get('active', False): return
    bounds = cage_data.get('bounds');
    if not bounds or None in bounds: return
    min_t, max_t, min_v, max_v = bounds; handles_px = {}; cage_data['handles_px'] = handles_px; handle_points_tv_absolute = {}
    width = max(max_t - min_t, 0.0001); height = max(max_v - min_v, 0.0001)
    for name, rel_pos in handle_points_tv_relative.items():
        abs_t = min_t + width * rel_pos[0]; abs_v = min_v + height * rel_pos[1]; handle_points_tv_absolute[name] = (abs_t, abs_v)
    cage_data['handles_tv'] = handle_points_tv_absolute
    bl_tv, br_tv, tr_tv, tl_tv = (handle_points_tv_absolute[n] for n in ["BL", "BR", "TR", "TL"])
    bl = graph_coords_to_view(context, *bl_tv); tr = graph_coords_to_view(context, *tr_tv); br = graph_coords_to_view(context, *br_tv); tl = graph_coords_to_view(context, *tl_tv)
    if all([bl, tr, br, tl]):
        vertices = (bl, br, tr, tl, bl); gpu.state.line_width_set(1.0); gpu.state.blend_set('ALPHA')
        batch = batch_for_shader(shader_2d, 'LINE_STRIP', {"pos": vertices}); shader_2d.bind(); shader_2d.uniform_float("color", (0.8, 0.8, 0.8, 0.8)); batch.draw(shader_2d); gpu.state.blend_set('NONE')
    corner_size = 4.0; edge_long = 6.0; edge_short = 3.0
    color_active = (1.0, 0.8, 0.0, 1.0); color_inactive = (1.0, 1.0, 1.0, 1.0)
    shader_2d.bind(); gpu.state.blend_set('ALPHA')
    for name, pos_tv in handle_points_tv_absolute.items():
        pos_px = graph_coords_to_view(context, *pos_tv)
        if pos_px:
             handles_px[name] = pos_px; x, y = pos_px
             if name in ['TR', 'TL', 'BR', 'BL']: half_w, half_h = corner_size, corner_size
             elif name in ['TM', 'BM']: half_w, half_h = edge_long, edge_short
             elif name in ['LM', 'RM']: half_w, half_h = edge_short, edge_long
             else: continue
             verts = ( (x - half_w, y - half_h), (x + half_w, y - half_h), (x + half_w, y + half_h), (x - half_w, y + half_h) )
             is_active_drag = (cage_data.get('dragging') and cage_data.get('active_handle_on_drag') == name)
             is_active_move = cage_data.get('is_moving')
             is_hover = (not cage_data.get('dragging') and not is_active_move and cage_data.get('active_handle') == name)
             color = color_active if (is_active_drag or is_active_move or is_hover) else color_inactive
             shader_2d.uniform_float("color", color)
             batch = batch_for_shader(shader_2d, 'TRI_FAN', {"pos": verts})
             batch.draw(shader_2d)
    gpu.state.blend_set('NONE')


# --- Modal Operator ---

class CURVE_OT_scale_cage(bpy.types.Operator):
    """Experimental scale cage with frame snapping"""
    bl_idname = "curve.scale_cage"
    bl_label = "Graph Scale Cage"
    bl_options = {'REGISTER', 'UNDO_GROUPED'}

    # Operator state properties
    cage_data: dict = {}
    selected_fcurve_keyframes: list = []
    start_bounds: tuple = (0,0,0,0)
    start_keyframes_co: dict = {}
    start_keyframes_handles: dict = {}
    is_dragging: bool = False
    active_handle_on_drag: str = None
    drag_start_keyframes_co: dict = {}
    drag_start_keyframes_handles: dict = {}
    is_moving: bool = False
    move_start_mouse_px: tuple = (0,0)
    move_start_keyframes_co: dict = {}
    move_start_keyframes_handles: dict = {}
    move_start_tv: tuple = (0,0)
    _draw_handle = None
    _initial_fcurves = set()

    @classmethod
    def poll(cls, context):
        return (context.area and context.area.type == 'GRAPH_EDITOR' and
                context.active_object and context.active_object.animation_data)

    def invoke(self, context, event):
        print("Invoke Scale Cage Operator") # Debug
        if context.space_data.use_normalization: self.report({'WARNING'}, "Turn off Normalize first: the cage can't map normalized curves."); return {'CANCELLED'}
        self.selected_fcurve_keyframes = get_selected_fcurve_keyframes(context)
        if not self.selected_fcurve_keyframes: self.report({'WARNING'}, "No valid selected keyframes found."); return {'CANCELLED'}
        self._initial_fcurves = set(fcurve for fcurve, kf in self.selected_fcurve_keyframes)
        if not self._initial_fcurves: self.report({'WARNING'}, "Could not determine F-Curves."); return {'CANCELLED'}
        self.display_factors = {fc: get_display_factor(context, fc) for fc in self._initial_fcurves}
        bounds = get_keyframe_bounds(self.selected_fcurve_keyframes, self.display_factors)
        if not bounds or None in bounds: self.report({'WARNING'}, "Could not determine keyframe bounds."); return {'CANCELLED'}
        self.start_bounds = bounds
        self.start_keyframes_co = {}; self.start_keyframes_handles = {}
        for fcurve, kf in self.selected_fcurve_keyframes:
             try: self.start_keyframes_co[kf] = kf.co.copy(); self.start_keyframes_handles[kf] = (kf.handle_left.copy(), kf.handle_right.copy())
             except (ReferenceError, AttributeError) as e: print(f"Warning: Keyframe {kf} invalid during setup: {e}"); pass
        if not self.start_keyframes_co: self.report({'WARNING'}, "No valid keyframe data stored."); return {'CANCELLED'}
        self._reset_action_states()
        self.cage_data = {'active': True, 'bounds': list(bounds), 'active_handle': None, 'handles_px': {}, 'handles_tv': {},
                          'dragging': self.is_dragging, 'active_handle_on_drag': self.active_handle_on_drag, 'is_moving': self.is_moving}
        args = (context, self.cage_data)
        try:
            if self._draw_handle:
                try: bpy.types.SpaceGraphEditor.draw_handler_remove(self._draw_handle, 'WINDOW')
                except ValueError: pass
            self._draw_handle = bpy.types.SpaceGraphEditor.draw_handler_add(draw_callback_px, args, 'WINDOW', 'POST_PIXEL')
            print(f"Draw handler added: {self._draw_handle}")
        except Exception as e:
            print(f"Error adding draw handler: {e}"); self.report({'ERROR'}, "Failed to add drawing handler."); return {'CANCELLED'}
        if context.area: context.area.tag_redraw()
        context.window_manager.modal_handler_add(self);
        print("Scale Cage Modal Started")
        return {'RUNNING_MODAL'}

    # --- Helper Methods ---
    def _reset_action_states(self):
        self.is_dragging = False; self.active_handle_on_drag = None
        self.drag_start_keyframes_co.clear(); self.drag_start_keyframes_handles.clear()
        self.is_moving = False
        self.move_start_keyframes_co.clear(); self.move_start_keyframes_handles.clear()
        if hasattr(self, 'cage_data') and self.cage_data:
             self.cage_data['dragging'] = False; self.cage_data['active_handle_on_drag'] = None
             self.cage_data['is_moving'] = False

    def _update_reference_state(self, context):
        print("Updating reference state...") # Debug
        current_bounds = get_keyframe_bounds(self.selected_fcurve_keyframes, self.display_factors)
        if current_bounds and None not in current_bounds:
            self.start_bounds = current_bounds
            self.start_keyframes_co.clear(); self.start_keyframes_handles.clear()
            for fcurve, kf in self.selected_fcurve_keyframes:
                 try: self.start_keyframes_co[kf] = kf.co.copy(); self.start_keyframes_handles[kf] = (kf.handle_left.copy(), kf.handle_right.copy())
                 except (ReferenceError, AttributeError): pass
            self.cage_data['bounds'] = list(current_bounds)
            if context.area: context.area.tag_redraw()
            print(f"Reference state updated. New bounds: {self.cage_data['bounds']}")
            return True
        else:
            print("Warning: Could not get valid bounds while updating reference state.")
            if context.area: context.area.tag_redraw()
            return False

    def _update_curves(self, modified_fcurves):
        if not modified_fcurves: return
        unique_fcurves = set(modified_fcurves) # Ensure uniqueness
        # print(f"Updating {len(unique_fcurves)} fcurves...") # Debug
        for fc in unique_fcurves:
            try: fc.update()
            except ReferenceError: pass
        self._rebind_keyframes()

    def _rebind_keyframes(self):
        """fc.update() re-sorts keys, so a stored Keyframe reference can end up pointing
        at a different key. Re-read them: selected keys keep their relative order."""
        old = [kf for _, kf in self.selected_fcurve_keyframes]
        new = [(fc, kf) for fc in dict.fromkeys(fc for fc, _ in self.selected_fcurve_keyframes)
               for kf in fc.keyframe_points if kf.select_control_point]
        for cache in (self.start_keyframes_co, self.start_keyframes_handles,
                      self.drag_start_keyframes_co, self.drag_start_keyframes_handles,
                      self.move_start_keyframes_co, self.move_start_keyframes_handles):
            moved = {kf: cache[o] for o, (_, kf) in zip(old, new) if o in cache}
            cache.clear(); cache.update(moved)
        self.selected_fcurve_keyframes = new

    def _revert_current_action(self, context):
        reverted_action = False; needs_redraw = False; epsilon = 0.00001
        fcurves_to_update = set()

        if self.is_moving:
            needs_update_local = False; print("Reverting current move...")
            for kf in list(self.move_start_keyframes_co.keys()):
                if kf not in self.move_start_keyframes_handles: continue
                try:
                    orig_co = self.move_start_keyframes_co[kf]; orig_hl, orig_hr = self.move_start_keyframes_handles[kf];
                    action_needed = False
                    if (kf.co - orig_co).length_squared > epsilon: kf.co = orig_co; action_needed = True
                    if (kf.handle_left - orig_hl).length_squared > epsilon: kf.handle_left = orig_hl; action_needed = True
                    if (kf.handle_right - orig_hr).length_squared > epsilon: kf.handle_right = orig_hr; action_needed = True
                    if action_needed:
                        needs_update_local = True
                        # Find the fcurve for this keyframe to update it
                        for fc, keyframe in self.selected_fcurve_keyframes:
                            if keyframe == kf:
                                fcurves_to_update.add(fc)
                                break
                except (ReferenceError, KeyError, AttributeError): continue
            self._update_curves(fcurves_to_update)
            reverted_action = True; needs_redraw = True
            self._reset_action_states()
            self._update_reference_state(context) # Update ref state based on reverted positions
        elif self.is_dragging:
            needs_update_local = False; print("Reverting current drag...")
            for kf in list(self.drag_start_keyframes_co.keys()):
                if kf not in self.drag_start_keyframes_handles: continue
                try:
                    orig_co = self.drag_start_keyframes_co[kf]; orig_hl, orig_hr = self.drag_start_keyframes_handles[kf];
                    action_needed = False
                    if (kf.co - orig_co).length_squared > epsilon: kf.co = orig_co; action_needed = True
                    if (kf.handle_left - orig_hl).length_squared > epsilon: kf.handle_left = orig_hl; action_needed = True
                    if (kf.handle_right - orig_hr).length_squared > epsilon: kf.handle_right = orig_hr; action_needed = True
                    if action_needed:
                        needs_update_local = True
                        for fc, keyframe in self.selected_fcurve_keyframes:
                            if keyframe == kf:
                                fcurves_to_update.add(fc)
                                break
                except (ReferenceError, KeyError, AttributeError): continue
            self._update_curves(fcurves_to_update)
            reverted_action = True; needs_redraw = True
            self._reset_action_states()
            self._update_reference_state(context) # Update ref state based on reverted positions

        if reverted_action:
             print("Action reverted, staying modal.")
             if context.area and needs_redraw: context.area.tag_redraw()
             return {'RUNNING_MODAL'}
        else:
             print("No active action to revert.")
             return {'PASS_THROUGH'} # Let Blender handle cancel if idle

    def _cleanup_modal_resources(self):
        print("Cleaning up modal resources (draw handler)...")
        if self._draw_handle:
            try: bpy.types.SpaceGraphEditor.draw_handler_remove(self._draw_handle, 'WINDOW'); print(f"Draw handler removed: {self._draw_handle}")
            except ValueError: print(f"Draw handler already removed? Handle: {self._draw_handle}")
            self._draw_handle = None

    def _cleanup_state_vars(self):
        print("Cleaning up state variables...")
        self.selected_fcurve_keyframes.clear(); self._initial_fcurves.clear()
        self.start_keyframes_co.clear(); self.start_keyframes_handles.clear()
        self.drag_start_keyframes_co.clear(); self.drag_start_keyframes_handles.clear()
        self.move_start_keyframes_co.clear(); self.move_start_keyframes_handles.clear()
        self.cage_data.clear(); self._reset_action_states()

    def _apply_final_snap(self, fcurves_to_check):
        """ Applies snapping to all selected keyframes after an operation finishes. """
        print("Applying final snap...") # Debug
        modified_fcurves_snap = set() # Track curves modified by snapping
        epsilon = 0.0001
        for fcurve, kf in self.selected_fcurve_keyframes:
            try:
                needs_snap_update = False
                current_t = kf.co.x
                current_hl_t = kf.handle_left.x
                current_hr_t = kf.handle_right.x

                snapped_t = round(current_t)
                snapped_hl_t = round(current_hl_t)
                snapped_hr_t = round(current_hr_t)

                if abs(snapped_t - current_t) > epsilon:
                    kf.co.x = snapped_t
                    needs_snap_update = True
                if abs(snapped_hl_t - current_hl_t) > epsilon:
                    kf.handle_left.x = snapped_hl_t
                    needs_snap_update = True
                if abs(snapped_hr_t - current_hr_t) > epsilon:
                    kf.handle_right.x = snapped_hr_t
                    needs_snap_update = True

                if needs_snap_update:
                    modified_fcurves_snap.add(fcurve) # Mark this fcurve for update
            except (ReferenceError, AttributeError):
                continue # Skip if keyframe is invalid

        # Update only the curves affected by the final snap
        self._update_curves(modified_fcurves_snap)


    # --- Main Modal Execution Logic ---
    def modal(self, context, event):
        if not context.area or context.area.type != 'GRAPH_EDITOR': return self.cancel(context)
        if context.area: context.area.tag_redraw()
        prefs = context.preferences.addons[__name__].preferences
        epsilon = 0.0001
        do_snap = prefs.snap_to_frames # Check snapping preference once per event

        # --- 1. Handle Active Actions (Move / Drag) ---
        if self.is_moving:
            if event.type == 'MOUSEMOVE':
                current_mouse_px = mathutils.Vector((event.mouse_region_x, event.mouse_region_y))
                current_tv = view_coords_to_graph(context, current_mouse_px.x, current_mouse_px.y)
                if current_tv and self.move_start_tv:
                    delta_tv = mathutils.Vector(current_tv) - mathutils.Vector(self.move_start_tv)
                    needs_update = False; modified_fcurves = set() # Track modified curves *during* move
                    for fcurve, kf in self.selected_fcurve_keyframes:
                        if kf not in self.move_start_keyframes_co: continue
                        try:
                            orig_co = self.move_start_keyframes_co[kf]; orig_hl, orig_hr = self.move_start_keyframes_handles[kf]
                            delta = mathutils.Vector((delta_tv.x, delta_tv.y / self.display_factors[fcurve]))
                            new_co = orig_co + delta; new_hl = orig_hl + delta; new_hr = orig_hr + delta
                            final_t = round(new_co.x) if do_snap else new_co.x
                            final_hl_t = round(new_hl.x) if do_snap else new_hl.x
                            final_hr_t = round(new_hr.x) if do_snap else new_hr.x
                            if abs(final_t - kf.co.x) > epsilon or abs(new_co.y - kf.co.y) > epsilon or \
                               abs(final_hl_t - kf.handle_left.x) > epsilon or abs(new_hl.y - kf.handle_left.y) > epsilon or \
                               abs(final_hr_t - kf.handle_right.x) > epsilon or abs(new_hr.y - kf.handle_right.y) > epsilon:
                                kf.co = (final_t, new_co.y); kf.handle_left = (final_hl_t, new_hl.y); kf.handle_right = (final_hr_t, new_hr.y)
                                needs_update = True; modified_fcurves.add(fcurve)
                        except (ReferenceError, KeyError, AttributeError) as e: print(f"Warning: Error applying move delta: {e}"); continue
                    self._update_curves(modified_fcurves)
                    current_visual_bounds = get_keyframe_bounds(self.selected_fcurve_keyframes, self.display_factors)
                    if current_visual_bounds and None not in current_visual_bounds: self.cage_data['bounds'] = list(current_visual_bounds)
                return {'RUNNING_MODAL'}

            elif event.type == 'MIDDLEMOUSE' and event.value == 'RELEASE':
                print("MMB Released - Finishing Move")
                self.is_moving = False; self.cage_data['is_moving'] = False
                # Apply final snap using the dedicated function, targeting all initial curves
                if do_snap: self._apply_final_snap(self._initial_fcurves)
                self._update_reference_state(context) # Update ref state based on final snapped pos
                self.move_start_keyframes_co.clear(); self.move_start_keyframes_handles.clear()
                return {'RUNNING_MODAL'}

            elif event.type in {'RIGHTMOUSE', 'ESC'}:
                 print("MMB Move Cancelled via RMB/ESC")
                 return self._revert_current_action(context)
            else: return {'RUNNING_MODAL'}

        elif self.is_dragging:
            if event.type == 'MOUSEMOVE':
                if not self.active_handle_on_drag: return {'RUNNING_MODAL'}
                current_tv = view_coords_to_graph(context, event.mouse_region_x, event.mouse_region_y)
                if not current_tv: return {'RUNNING_MODAL'}
                min_t0, max_t0, min_v0, max_v0 = self.start_bounds
                width0 = max(max_t0 - min_t0, epsilon); height0 = max(max_v0 - min_v0, epsilon)
                current_t, current_v = current_tv
                scale_x, scale_y = 1.0, 1.0; translate_x, translate_y = 0.0, 0.0
                # Calculate Affine Parameters
                if prefs.use_center_pivot:
                    center_t=(min_t0+max_t0)/2.0; center_v=(min_v0+max_v0)/2.0; center_pivot=mathutils.Vector((center_t, center_v))
                    start_handle_tv=self.drag_start_handle_tv
                    if start_handle_tv:
                        start_handle_vec=mathutils.Vector(start_handle_tv)-center_pivot; current_mouse_vec=mathutils.Vector(current_tv)-center_pivot
                        if self.active_handle_on_drag in ['RM','LM']: scale_x=current_mouse_vec.x/start_handle_vec.x if abs(start_handle_vec.x)>epsilon else 1.0; scale_x=max(scale_x,epsilon); scale_y=1.0
                        elif self.active_handle_on_drag in ['TM','BM']: scale_y=current_mouse_vec.y/start_handle_vec.y if abs(start_handle_vec.y)>epsilon else 1.0; scale_y=max(scale_y,epsilon); scale_x=1.0
                        elif self.active_handle_on_drag in ['TR','TL','BR','BL']: dist_start=start_handle_vec.length; dist_current=current_mouse_vec.length; s=dist_current/dist_start if dist_start>epsilon else 1.0; s=max(s,epsilon); scale_x=scale_y=s
                        translate_x=center_t*(1.0-scale_x); translate_y=center_v*(1.0-scale_y)
                else:
                    active_handle = self.active_handle_on_drag
                    if active_handle == 'BM': scale_x=1.0; translate_x=0.0; scale_y=(max_v0-current_v)/height0; translate_y=max_v0*(1.0-scale_y)
                    elif active_handle == 'TM': scale_x=1.0; translate_x=0.0; scale_y=(current_v-min_v0)/height0; translate_y=min_v0*(1.0-scale_y)
                    elif active_handle == 'LM': scale_y=1.0; translate_y=0.0; scale_x=(max_t0-current_t)/width0; translate_x=max_t0*(1.0-scale_x)
                    elif active_handle == 'RM': scale_y=1.0; translate_y=0.0; scale_x=(current_t-min_t0)/width0; translate_x=min_t0*(1.0-scale_x)
                    elif active_handle in ['TR','TL','BR','BL']:
                        if active_handle == 'TR': pivot_t, pivot_v = min_t0, min_v0; start_t, start_v = max_t0, max_v0
                        elif active_handle == 'TL': pivot_t, pivot_v = max_t0, min_v0; start_t, start_v = min_t0, max_v0
                        elif active_handle == 'BR': pivot_t, pivot_v = min_t0, max_v0; start_t, start_v = max_t0, min_v0
                        else: pivot_t, pivot_v = max_t0, max_v0; start_t, start_v = min_t0, min_v0
                        start_delta_t = start_t - pivot_t; start_delta_v = start_v - pivot_v
                        current_delta_t = current_t - pivot_t; current_delta_v = current_v - pivot_v
                        scale_x = current_delta_t / start_delta_t if abs(start_delta_t) > epsilon else 1.0
                        scale_y = current_delta_v / start_delta_v if abs(start_delta_v) > epsilon else 1.0
                        scale_x = max(scale_x, epsilon); scale_y = max(scale_y, epsilon)
                        translate_x = pivot_t * (1.0 - scale_x); translate_y = pivot_v * (1.0 - scale_y)
                # Apply Affine Transformation
                needs_update = False; modified_fcurves = set() # Track modified curves *during* drag
                for fcurve, kf in self.selected_fcurve_keyframes:
                     if kf not in self.drag_start_keyframes_co: continue
                     try:
                         orig_co = self.drag_start_keyframes_co[kf]; orig_hl, orig_hr = self.drag_start_keyframes_handles[kf]
                         offset_v = translate_y / self.display_factors[fcurve] # translate_y is in view units
                         new_t = scale_x * orig_co.x + translate_x; new_v = scale_y * orig_co.y + offset_v
                         new_hl_t = scale_x * orig_hl.x + translate_x; new_hl_v = scale_y * orig_hl.y + offset_v
                         new_hr_t = scale_x * orig_hr.x + translate_x; new_hr_v = scale_y * orig_hr.y + offset_v
                         final_t = round(new_t) if do_snap else new_t
                         final_hl_t = round(new_hl_t) if do_snap else new_hl_t
                         final_hr_t = round(new_hr_t) if do_snap else new_hr_t
                         if abs(final_t - kf.co.x) > epsilon or abs(new_v - kf.co.y) > epsilon or \
                            abs(final_hl_t - kf.handle_left.x) > epsilon or abs(new_hl_v - kf.handle_left.y) > epsilon or \
                            abs(final_hr_t - kf.handle_right.x) > epsilon or abs(new_hr_v - kf.handle_right.y) > epsilon:
                             kf.co = (final_t, new_v); kf.handle_left = (final_hl_t, new_hl_v); kf.handle_right = (final_hr_t, new_hr_v)
                             needs_update = True; modified_fcurves.add(fcurve)
                     except (ReferenceError, KeyError, AttributeError) as e: print(f"Warning: Error applying affine transform: {e}"); continue
                self._update_curves(modified_fcurves)
                current_visual_bounds = get_keyframe_bounds(self.selected_fcurve_keyframes, self.display_factors)
                if current_visual_bounds and None not in current_visual_bounds: self.cage_data['bounds'] = list(current_visual_bounds)
                return {'RUNNING_MODAL'}
            elif event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
                 print("LMB Released - Finishing Scale/Affine Drag")
                 self.is_dragging = False; self.active_handle_on_drag = None; self.cage_data['dragging'] = False; self.cage_data['active_handle_on_drag'] = None
                 # Apply final snap using the dedicated function
                 if do_snap: self._apply_final_snap(self._initial_fcurves)
                 self._update_reference_state(context)
                 self.drag_start_keyframes_co.clear(); self.drag_start_keyframes_handles.clear()
                 return {'RUNNING_MODAL'}
            elif event.type in {'RIGHTMOUSE', 'ESC'}:
                 print("LMB Drag Cancelled via RMB/ESC")
                 return self._revert_current_action(context)
            else: return {'RUNNING_MODAL'}

        # --- 2. Handle Idle State ---
        else: # Not dragging and not moving
            if event.type == 'MOUSEMOVE':
                hover_handle = None; handles_px = self.cage_data.get('handles_px', {}); min_dist_sq = (10**2)
                for name, pos_px in handles_px.items():
                     if pos_px:
                         dist_sq = (event.mouse_region_x - pos_px[0])**2 + (event.mouse_region_y - pos_px[1])**2
                         if dist_sq < min_dist_sq: min_dist_sq = dist_sq; hover_handle = name
                self.cage_data['active_handle'] = hover_handle
                return {'PASS_THROUGH'}
            elif event.type == 'LEFTMOUSE' and event.value == 'PRESS':
                if self.cage_data.get('active_handle'):
                    print("LMB Press on handle - Starting Drag")
                    self.is_dragging = True; self.active_handle_on_drag = self.cage_data['active_handle']
                    self.cage_data['dragging'] = True; self.cage_data['active_handle_on_drag'] = self.active_handle_on_drag
                    self.drag_start_handle_tv = self.cage_data['handles_tv'].get(self.active_handle_on_drag)
                    self.drag_start_keyframes_co.clear(); self.drag_start_keyframes_handles.clear()
                    try:
                         for fcurve, kf in self.selected_fcurve_keyframes: self.drag_start_keyframes_co[kf] = kf.co.copy(); self.drag_start_keyframes_handles[kf] = (kf.handle_left.copy(), kf.handle_right.copy())
                    except (ReferenceError, AttributeError, KeyError) as e: self.report({'ERROR'}, f"Keyframe invalid at drag start: {e}"); return self.cancel(context)
                    return {'RUNNING_MODAL'}
                else:
                    print("LMB Press outside handle - Finishing")
                    return self.finish(context)
            elif event.type == 'MIDDLEMOUSE' and event.value == 'PRESS':
                print("MMB Press - Starting Move")
                self.is_moving = True; self.cage_data['is_moving'] = True
                self.move_start_mouse_px = mathutils.Vector((event.mouse_region_x, event.mouse_region_y))
                self.move_start_tv = view_coords_to_graph(context, self.move_start_mouse_px.x, self.move_start_mouse_px.y)
                if not self.move_start_tv: self.report({'WARNING'}, "Could not get start graph coords for move."); self._reset_action_states(); return {'PASS_THROUGH'}
                self.move_start_keyframes_co.clear(); self.move_start_keyframes_handles.clear()
                try:
                     for fcurve, kf in self.selected_fcurve_keyframes: self.move_start_keyframes_co[kf] = kf.co.copy(); self.move_start_keyframes_handles[kf] = (kf.handle_left.copy(), kf.handle_right.copy())
                except (ReferenceError, AttributeError, KeyError) as e: self.report({'ERROR'}, f"Keyframe invalid at move start: {e}"); return self.cancel(context)
                return {'RUNNING_MODAL'}
            elif event.type in {'RIGHTMOUSE', 'ESC'}:
                print("Cancel request while idle")
                return self.cancel(context) # Fully cancel if idle
            elif event.type in {'RET', 'NUMPAD_ENTER', 'SPACE'}:
                print("Confirm request while idle")
                return self.finish(context) # Confirm if idle
            else: return {'PASS_THROUGH'} # Pass through other idle events

    def finish(self, context):
        """ Cleans up and confirms the entire operation. """
        print("Finishing Scale Cage operation.") # Debug
        prefs = context.preferences.addons[__name__].preferences
        if prefs.snap_to_frames:
             # Pass the set of all curves affected during the entire operation
             self._apply_final_snap(self._initial_fcurves)

        self._cleanup_modal_resources()
        # Curves were already updated by _apply_final_snap if needed
        self._cleanup_state_vars();
        return {'FINISHED'}

    def cancel(self, context):
        """ Cleans up and cancels the entire operation. Revert handled by UNDO. """
        print("Cancelling scale cage operator fully (cancel method).") # Debug
        self._cleanup_modal_resources() # Remove handlers
        self.report({'INFO'}, "Scale cage cancelled")
        self._cleanup_state_vars(); # Clear python state
        if context.area: context.area.tag_redraw() # Redraw to remove cage
        return {'CANCELLED'}


# --- Panel for the Sidebar ---
class VIEW3D_PT_graph_scale_cage(bpy.types.Panel):
    bl_label = "Scale Cage Tool"; bl_idname = "GRAPH_PT_scale_cage_tool"
    bl_space_type = 'GRAPH_EDITOR'; bl_region_type = 'UI'; bl_category = "Tool"
    def draw(self, context):
        layout = self.layout; col = layout.column(align=True)
        prefs = context.preferences.addons.get(__name__)
        if prefs: prefs = prefs.preferences
        else: prefs = None

        col.operator(CURVE_OT_scale_cage.bl_idname, text="Activate Scale Cage", icon='MESH_CUBE')
        if prefs:
            col.prop(prefs, "use_center_pivot", text="Mirror Mode")
            col.prop(prefs, "snap_to_frames") # Add snap toggle
        else: col.label(text="Preferences not found.")

        col.separator()
        box = col.box(); box.label(text="Instructions:", icon='INFO')
        col_instr = box.column(align=True); col_instr.scale_y = 0.8
        col_instr.label(text="- Select keyframes first."); col_instr.label(text="- Click 'Activate Scale Cage'.")
        col_instr.label(text="- LMB Drag handles to scale."); col_instr.label(text="- MMB Drag cage to move.")
        col_instr.label(text="- Release mouse updates reference.")
        col_instr.label(text="- LMB click empty space OR"); col_instr.label(text="  Enter/Space to Confirm All.")
        col_instr.label(text="- RMB or Esc to Cancel Current"); col_instr.label(text="  Action or Exit Operator.")
        col.separator(); col.label(text="WARNING: Experimental!", icon='ERROR')
        col.label(text="Coordinate mapping errors"); col.label(text="likely cause residual movement"); col.label(text="and jumps (esp. zoom/pan).")

# --- Registration ---
classes = (ScaleCagePreferences, CURVE_OT_scale_cage, VIEW3D_PT_graph_scale_cage)
def register():
    print("Registering Scale Cage v10") # Debug
    for cls in classes: bpy.utils.register_class(cls)
def unregister():
    print("Unregistering Scale Cage v10") # Debug
    for cls in reversed(classes):
        try: bpy.utils.unregister_class(cls)
        except RuntimeError: pass
if __name__ == "__main__":
    try: unregister()
    except Exception as e: print(f"Previous unregister failed: {e}")
    register()