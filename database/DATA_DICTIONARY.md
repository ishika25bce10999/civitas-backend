# CIVITAS data dictionary

| Table | Purpose | Key fields |
|---|---|---|
| projects | Planning projects | project_id, planning_mode, city_name |
| study_areas | City/site boundary and type | area_id, project_id, area_type, crs |
| grid_cells | Per-cell spatial/environmental inputs | grid_id, geometry, heat_score, vegetation_score, builtup_score, ventilation_score, access_score, protected |
| risk_assessments | Computed indicators | climate_vulnerability (0-100), risk_level, risk_colour, suitability_score |
| facilities | Existing public facilities | facility_type, name, latitude/longitude |
| planning_recommendations | Suggested interventions | priority, explanation, suggested_action, status |
| planning_scenarios | Alternative designs | scenario_type, parameters_json |
| scenario_metrics | Before/after metrics | metric_name, baseline_value, proposed_value |
| city_models | Old/new 2D and 3D model assets | model_type, asset_path, is_baseline |

## Indicator definitions
- `heat_score`: relative heat indicator, 0 cool to 1 hot.
- `vegetation_score`: vegetation presence/health, 0 low to 1 high.
- `builtup_score`: built-up intensity proxy, 0 low to 1 high.
- `ventilation_score`: modelled ventilation-constraint proxy, 0 low to 1 high.
- `access_score`: relative access/connectivity indicator, 0 low to 1 high.
- `protected`: true when development should be excluded or reviewed.

## Risk score
Prototype formula:
`100 * (0.35*heat + 0.25*builtup + 0.20*(1-vegetation) + 0.20*ventilation)`

Prototype bands: Low 0–34, Moderate 35–49, High 50–64, Critical 65–100.
These are prototype thresholds and require local calibration. They are not regulatory standards.

## Facilities
Supported facility types: hospital, school, fire_station, police_station, park, public_transport_hub.
The facilities table is intentionally empty until verified facility locations are imported.
