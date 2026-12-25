# Blender Graph Editor Scale Cage Addon

An experimental cage-style transformation tool for the Blender Graph Editor, designed for easy keyframe scaling, moving, and frame snapping.

## Features
- **Cage Handles:** Scale selected keyframes horizontally/vertically or from corners/edges.
- **MMB Move:** Middle-mouse drag inside the Graph Editor to translate selected keyframes.
- **Mirror Mode (Center Pivot):** Scale relative to the center of the selection instead of the opposite edge/corner (configurable in Add-on Preferences).
- **Frame Snapping:** Snap keyframe time (and handles) to whole frames during transformation.
- **Release Reset:** Updating the reference bounds when releasing the mouse for cumulative adjustments.

## Compatibility
- **Blender:** 3.6.0 or newer
- **Category:** Animation / Graph Editor

## Installation
1. Download `curve_editor_scale_cage.py` from this repository.
2. Open Blender and go to **Edit → Preferences → Add-ons**.
3. Click **Install...** (or **Install from Disk** in Blender 3.6+) and select `curve_editor_scale_cage.py`.
4. Enable the checkbox next to **Graph Editor Scale Cage**.

## Usage
1. Select keyframes in the **Graph Editor**.
2. Open the Sidebar (`N` key) → **Tool** tab → **Scale Cage Tool** panel.
3. Click **Activate Scale Cage**.
4. Use the on-screen handles:
   - **LMB Drag handles:** Scale/affine transform.
   - **MMB Drag:** Move cage/keyframes.
   - **Enter / Space / LMB outside:** Confirm operation.
   - **RMB / Esc:** Cancel current action or exit operator.

## Add-on Preferences
Go to **Edit → Preferences → Add-ons → Graph Editor Scale Cage** to toggle:
- **Mirror Mode (Center Pivot)**
- **Snap Time to Frames**

## Warning
This addon is **highly experimental**. Coordinate mapping issues under heavy zoom/pan or normalized curves may cause residual movement or jumps. Use with caution and save your file first.

## License
GNU General Public License v3.0 (see `LICENSE` for details).
