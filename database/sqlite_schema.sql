
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS projects (
  project_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  planning_mode TEXT NOT NULL CHECK(planning_mode IN ('urban_regeneration','new_city')),
  city_name TEXT,
  state_name TEXT,
  country TEXT DEFAULT 'India',
  description TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS study_areas (
  area_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
  area_name TEXT NOT NULL,
  area_type TEXT NOT NULL CHECK(area_type IN ('existing_city','greenfield','underdeveloped')),
  crs TEXT NOT NULL DEFAULT 'EPSG:4326',
  boundary_geojson TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS grid_cells (
  grid_id TEXT PRIMARY KEY,
  area_id TEXT NOT NULL REFERENCES study_areas(area_id) ON DELETE CASCADE,
  geometry_geojson TEXT NOT NULL,
  heat_score REAL CHECK(heat_score BETWEEN 0 AND 1),
  vegetation_score REAL CHECK(vegetation_score BETWEEN 0 AND 1),
  builtup_score REAL CHECK(builtup_score BETWEEN 0 AND 1),
  ventilation_score REAL CHECK(ventilation_score BETWEEN 0 AND 1),
  access_score REAL CHECK(access_score BETWEEN 0 AND 1),
  protected INTEGER NOT NULL DEFAULT 0,
  data_source TEXT DEFAULT 'synthetic_demo',
  is_synthetic INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS risk_assessments (
  assessment_id INTEGER PRIMARY KEY AUTOINCREMENT,
  grid_id TEXT NOT NULL REFERENCES grid_cells(grid_id) ON DELETE CASCADE,
  climate_vulnerability INTEGER NOT NULL CHECK(climate_vulnerability BETWEEN 0 AND 100),
  risk_level TEXT NOT NULL CHECK(risk_level IN ('Low','Moderate','High','Critical')),
  suitability_score REAL NOT NULL,
  risk_colour TEXT NOT NULL,
  assessed_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS facilities (
  facility_id TEXT PRIMARY KEY,
  area_id TEXT NOT NULL REFERENCES study_areas(area_id) ON DELETE CASCADE,
  facility_type TEXT NOT NULL CHECK(facility_type IN
    ('hospital','school','fire_station','police_station','park','public_transport_hub')),
  name TEXT NOT NULL,
  latitude REAL,
  longitude REAL,
  source TEXT DEFAULT 'user_import',
  is_synthetic INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS planning_recommendations (
  recommendation_id TEXT PRIMARY KEY,
  grid_id TEXT NOT NULL REFERENCES grid_cells(grid_id) ON DELETE CASCADE,
  priority TEXT NOT NULL CHECK(priority IN ('Low','Medium','High','Critical')),
  recommendation_type TEXT NOT NULL,
  explanation TEXT NOT NULL,
  suggested_action TEXT NOT NULL,
  status TEXT DEFAULT 'proposed' CHECK(status IN ('proposed','accepted','rejected','completed'))
);

CREATE TABLE IF NOT EXISTS planning_scenarios (
  scenario_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
  scenario_name TEXT NOT NULL,
  scenario_type TEXT NOT NULL,
  description TEXT,
  parameters_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS scenario_metrics (
  metric_id INTEGER PRIMARY KEY AUTOINCREMENT,
  scenario_id TEXT NOT NULL REFERENCES planning_scenarios(scenario_id) ON DELETE CASCADE,
  metric_name TEXT NOT NULL,
  baseline_value REAL,
  proposed_value REAL,
  unit TEXT,
  note TEXT
);

CREATE TABLE IF NOT EXISTS city_models (
  model_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
  version_name TEXT NOT NULL,
  model_type TEXT NOT NULL CHECK(model_type IN ('existing_2d','proposed_2d','existing_3d','proposed_3d')),
  asset_path TEXT,
  metadata_json TEXT NOT NULL DEFAULT '{}',
  is_baseline INTEGER NOT NULL DEFAULT 0,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_grid_area ON grid_cells(area_id);
CREATE INDEX IF NOT EXISTS idx_risk_grid ON risk_assessments(grid_id);
CREATE INDEX IF NOT EXISTS idx_facility_area_type ON facilities(area_id, facility_type);
CREATE INDEX IF NOT EXISTS idx_recommendation_grid ON planning_recommendations(grid_id);
