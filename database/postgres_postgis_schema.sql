
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS projects (
  project_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  planning_mode TEXT NOT NULL CHECK(planning_mode IN ('urban_regeneration','new_city')),
  city_name TEXT, state_name TEXT, country TEXT DEFAULT 'India',
  description TEXT, created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS study_areas (
  area_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
  area_name TEXT NOT NULL,
  area_type TEXT NOT NULL CHECK(area_type IN ('existing_city','greenfield','underdeveloped')),
  crs TEXT NOT NULL DEFAULT 'EPSG:4326',
  boundary GEOMETRY(Geometry,4326),
  created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS grid_cells (
  grid_id TEXT PRIMARY KEY,
  area_id TEXT NOT NULL REFERENCES study_areas(area_id) ON DELETE CASCADE,
  geom GEOMETRY(Polygon,4326) NOT NULL,
  heat_score DOUBLE PRECISION CHECK(heat_score BETWEEN 0 AND 1),
  vegetation_score DOUBLE PRECISION CHECK(vegetation_score BETWEEN 0 AND 1),
  builtup_score DOUBLE PRECISION CHECK(builtup_score BETWEEN 0 AND 1),
  ventilation_score DOUBLE PRECISION CHECK(ventilation_score BETWEEN 0 AND 1),
  access_score DOUBLE PRECISION CHECK(access_score BETWEEN 0 AND 1),
  protected BOOLEAN DEFAULT FALSE,
  data_source TEXT DEFAULT 'synthetic_demo',
  is_synthetic BOOLEAN DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS risk_assessments (
  assessment_id BIGSERIAL PRIMARY KEY,
  grid_id TEXT NOT NULL REFERENCES grid_cells(grid_id) ON DELETE CASCADE,
  climate_vulnerability INTEGER NOT NULL CHECK(climate_vulnerability BETWEEN 0 AND 100),
  risk_level TEXT NOT NULL CHECK(risk_level IN ('Low','Moderate','High','Critical')),
  suitability_score DOUBLE PRECISION NOT NULL,
  risk_colour TEXT NOT NULL,
  assessed_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS facilities (
  facility_id TEXT PRIMARY KEY,
  area_id TEXT NOT NULL REFERENCES study_areas(area_id) ON DELETE CASCADE,
  facility_type TEXT NOT NULL CHECK(facility_type IN
    ('hospital','school','fire_station','police_station','park','public_transport_hub')),
  name TEXT NOT NULL,
  location GEOMETRY(Point,4326),
  source TEXT DEFAULT 'user_import',
  is_synthetic BOOLEAN DEFAULT FALSE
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
  scenario_name TEXT NOT NULL, scenario_type TEXT NOT NULL,
  description TEXT, parameters JSONB DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS scenario_metrics (
  metric_id BIGSERIAL PRIMARY KEY,
  scenario_id TEXT NOT NULL REFERENCES planning_scenarios(scenario_id) ON DELETE CASCADE,
  metric_name TEXT NOT NULL, baseline_value DOUBLE PRECISION,
  proposed_value DOUBLE PRECISION, unit TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS city_models (
  model_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
  version_name TEXT NOT NULL,
  model_type TEXT NOT NULL CHECK(model_type IN ('existing_2d','proposed_2d','existing_3d','proposed_3d')),
  asset_path TEXT, metadata JSONB DEFAULT '{}'::jsonb,
  is_baseline BOOLEAN DEFAULT FALSE,
  created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_grid_geom ON grid_cells USING GIST(geom);
CREATE INDEX IF NOT EXISTS idx_facility_location ON facilities USING GIST(location);
CREATE INDEX IF NOT EXISTS idx_grid_area ON grid_cells(area_id);
