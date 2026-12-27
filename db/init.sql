-- Local development only: change these passwords before hosting anywhere.
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE places (
    osm_id   bigint PRIMARY KEY,
    name     text,
    category text NOT NULL,
    geom     geography(Point, 4326) NOT NULL
);
CREATE INDEX places_geom_idx ON places USING gist (geom);

CREATE ROLE reader LOGIN PASSWORD 'reader';
GRANT SELECT ON places TO reader;
