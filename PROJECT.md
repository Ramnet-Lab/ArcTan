# Project Outline: Terrain-Dependent Horizon Mapper + TLE Visibility Planner

## 1. Project Title
**HorizonScan: Terrain-Aware Horizon Visualization and Satellite Visibility Planning**

## 2. Thesis Statement
A user can select any coordinate on Earth and generate a terrain-dependent “visual horizon” boundary that represents the farthest line-of-sight in each direction. By combining this local horizon mask with satellite Two-Line Element (TLE) orbital data and solar illumination constraints, the system can predict when a given object (satellite, aircraft, or any line-of-sight target) becomes visible, where it will appear relative to the terrain horizon, and when it will set behind terrain.

## 3. Problem Statement
Most satellite pass predictors assume a flat horizon (0° elevation mask) or a user-specified generic mask (like 10°). Real-world visibility is terrain-limited. Mountains and ridgelines raise the effective horizon differently by azimuth. This project builds a high-fidelity horizon model from DEM terrain data and uses it to improve:
- Where the true horizon lies (terrain dependent)
- When an object is actually visible above that horizon
- When lighting conditions allow visual observation (night, twilight, sunlit object)

## 4. Primary Goals
### 4.1 Terrain Horizon Tool
- Let user specify an observer location (lat, lon) and optional observer height above ground.
- Compute a terrain-dependent horizon boundary as a polyline/polygon around the observer.
- Provide sampled results in 5° azimuth bins (or configurable step).
- Allow hover interaction on the horizon edge to show:
  - Azimuth (bin center)
  - Horizon point coordinates
  - Terrain elevation at the horizon point
  - Distance to horizon point
  - Elevation angle of the horizon (effective mask angle)

### 4.2 Added Feature: TLE-Based Visibility Windows
- Accept TLE input for a specific object (satellite).
- Predict future passes over an observer location.
- Determine *terrain-corrected* visible intervals based on the computed horizon mask.
- Apply observation constraints:
  - Object altitude above terrain horizon (not just above 0°)
  - Minimum elevation threshold (optional)
  - Lighting rules for visual observation:
    - Observer in darkness or twilight (configurable)
    - Object illuminated by the Sun (common for satellite spotting)

## 5. User Stories
### Core Terrain Features
1. As a user, I can click a point on the globe and create an observer marker.
2. As a user, I can see a “horizon ring” drawn on the map that depends on terrain.
3. As a user, I can hover the horizon edge and see the terrain elevation and azimuth for that segment.
4. As a user, I can change azimuth step (5°, 2°, 10°) and maximum range for horizon computation.

### TLE Visibility Features
5. As a user, I can paste or upload TLE data for a satellite.
6. As a user, I can select a date range (next 24 hours, next week) and see predicted passes.
7. As a user, each pass shows “terrain-visible start” and “terrain-visible end” times.
8. As a user, I can see a sky track overlay (azimuth, elevation vs time) and identify the first time it clears my terrain horizon.
9. As a user, I can filter to “visually observable” passes where:
   - the object is sunlit
   - I am in darkness or twilight
   - the object is above the terrain mask by a minimum margin

## 6. System Overview
### 6.1 Data Inputs
- Observer location: latitude, longitude
- Observer height: meters above ground (optional)
- DEM elevation raster(s): local cache or remote source
- TLE data for object(s)
- Time window for prediction
- User settings:
  - Azimuth step (default 5°)
  - Max horizon distance (km)
  - Sampling resolution along rays
  - Visibility thresholds (min elevation margin, twilight definitions)

### 6.2 Primary Outputs
- Horizon mask dataset:
  - For each azimuth bin: horizon point lat/lon, terrain elev, distance, horizon elevation angle
- Map visualization:
  - Horizon polyline/polygon
  - Optional radial rays or sector overlays
- Pass predictions:
  - Pass list with times, peak elevation, azimuths, duration
  - Terrain-adjusted visible interval
  - Optional “visual” interval using lighting constraints
- Optional exports:
  - GeoJSON for horizon line
  - CSV/JSON for horizon samples and pass results

## 7. Key Concepts and Definitions
- **DEM (Digital Elevation Model):** Raster grid of terrain elevation.
- **Terrain horizon (effective horizon):** The maximum elevation angle encountered along a ray for a given azimuth.
- **Horizon mask:** A function mapping azimuth to minimum required elevation angle for visibility.
- **TLE:** Two-line orbital elements describing a satellite orbit for propagation.
- **Pass:** Interval where a satellite is above the geometric horizon and above a defined elevation threshold.
- **Sunlit satellite condition:** Satellite is illuminated by the Sun (not in Earth’s shadow).
- **Observer darkness condition:** Sun is below a defined angle under the observer’s local horizon (civil/nautical/astronomical twilight thresholds).

## 8. Technical Approach (No Code)
### 8.1 Terrain Horizon Computation
For each azimuth:
1. Sample points along a ray from observer out to max range.
2. At each sample, fetch terrain elevation from DEM.
3. Compute elevation angle from observer to that terrain point.
4. The horizon for that azimuth is the point with the maximum elevation angle.
5. Store the horizon point and metadata.

Recommended behaviors:
- Use a projected coordinate system for distance accuracy.
- Tune sampling step relative to DEM resolution.
- Cache DEM window around observer for performance.

### 8.2 Map Rendering and Hover
- Render the horizon boundary as connected segments between azimuth bins.
- Store per-segment metadata for hit-testing and tooltips.
- On hover, display azimuth bin info and terrain elevation at horizon point.

### 8.3 TLE Pass Prediction Integration
High level pass workflow:
1. Parse TLE for target object.
2. Propagate orbit over the selected time window.
3. Compute satellite topocentric position from observer (azimuth, elevation over time).
4. Determine visible intervals using horizon mask:
   - Visible when satellite elevation > horizon mask elevation angle at that azimuth (+ optional margin).
5. Apply lighting constraints (optional):
   - Observer sun altitude test (darkness or twilight)
   - Satellite sunlit test (not eclipsed by Earth)
6. Output final pass windows with timestamps.

## 9. UI/UX Outline
### 9.1 Main Map View
- Click to place observer marker.
- Toggle: show/hide horizon ring.
- Control panel:
  - Azimuth step
  - Max range
  - Observer height
  - DEM source indicator

### 9.2 Horizon Inspection
- Hover horizon edge: tooltip shows azimuth, horizon elevation, distance, angle.
- Optional: click a segment to pin details and show a ray profile chart (distance vs elevation angle).

### 9.3 Satellite Visibility Panel
- TLE input area (paste, upload, select saved objects).
- Time range selector.
- Results list of passes:
  - Start, peak, end
  - Terrain-visible start/end
  - Peak elevation
  - Pass direction (example: W to E)
  - Visual rating (optional filter)

### 9.4 Optional Sky View
- Polar sky plot style overlay:
  - Azimuth around circle
  - Elevation as radius
  - Satellite track line
  - Terrain mask boundary

## 10. Data Model Outline
### 10.1 Horizon Mask Record (per azimuth bin)
- azimuth_deg
- horizon_lat
- horizon_lon
- horizon_terrain_elev_m
- horizon_distance_m
- horizon_elevation_angle_deg

### 10.2 Pass Record
- object_id, object_name (optional)
- pass_start_time
- pass_peak_time
- pass_end_time
- peak_elevation_deg
- peak_azimuth_deg
- terrain_visible_start_time
- terrain_visible_end_time
- visual_start_time (optional)
- visual_end_time (optional)
- notes (example: “satellite eclipsed during mid-pass”)

## 11. Accuracy and Limitations
- DEM resolution limits the fidelity of the horizon.
- Atmospheric refraction and Earth curvature matter at long distances and can be optionally modeled.
- Vegetation and buildings are not included if using bare-earth DEM.
- TLE propagation accuracy degrades as TLE ages. Recent TLEs produce better predictions.
- Lighting prediction depends on sun position models and eclipse determination.

## 12. Performance Targets
- Horizon computation should feel interactive for typical ranges:
  - Example target: under a few seconds for 360° at 5° steps with moderate max range.
- Pass prediction should generate results quickly for a typical window (24 hours to 7 days).
- Cache results keyed by:
  - observer location
  - DEM source and resolution
  - azimuth step and max range

## 13. Validation Plan
### Terrain Horizon Validation
- Compare horizon angles against known local ridgelines using map profiles.
- Spot-check several azimuths with manual DEM profile inspection.

### TLE Visibility Validation
- Compare predicted terrain-corrected visibility windows against:
  - user observations
  - camera recordings
  - established pass prediction tools using a generic elevation mask
- Confirm that terrain masking explains differences from flat-horizon predictions.

## 14. Milestones
1. DEM ingestion and local sampling pipeline
2. Horizon mask computation with 5° bins
3. Map rendering of horizon polyline and hover tooltips
4. TLE parsing and orbit propagation for observer az/el
5. Terrain-aware visibility detection using horizon mask
6. Lighting constraints (observer twilight + satellite sunlit)
7. UI polish, exports, caching, and performance tuning

## 15. Stretch Features
- Multiple observers and comparative horizon masks
- Batch processing for many coordinates
- Real-time tracking and live “visible now” indicator
- Weather and cloud cover integration (forecast-based observation quality)
- Camera pointing assistance (azimuth/elevation to motorized mount)

## 16. Deliverables
- Web-based interactive map tool
- Horizon mask generator with hover inspection
- TLE-based pass predictor with terrain-corrected visibility times
- Exportable datasets (GeoJSON/CSV/JSON)
- Documentation describing assumptions, limitations, and validation results
