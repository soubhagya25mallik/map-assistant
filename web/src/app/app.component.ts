import { AfterViewInit, Component, ElementRef, OnDestroy, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import * as L from 'leaflet';
import { finalize } from 'rxjs';
import { AskService } from './ask.service';
import { AgentStep, AskResponse, Place } from './models';

const DEFAULT_LAT = 22.5958;
const DEFAULT_LON = 88.2636;
const DEFAULT_ZOOM = 14;
const MIN_RADIUS = 100;
const MAX_RADIUS = 10000;
const DATA_AREA_MIN_LAT = 22.53;
const DATA_AREA_MAX_LAT = 22.65;
const DATA_AREA_MIN_LON = 88.24;
const DATA_AREA_MAX_LON = 88.35;

const CATEGORY_COLORS: Record<string, string> = {
  school: '#16a34a',
  college: '#7c3aed',
  hospital: '#dc2626',
  pharmacy: '#0891b2',
  bank: '#d97706',
  police: '#2563eb',
};
const DEFAULT_CATEGORY_COLOR = '#475569';
const SEARCH_COLOR = '#111827';
const CIRCLE_COLOR = '#2563eb';

export interface LegendItem {
  label: string;
  color: string;
  ring?: boolean;
}

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css'
})
export class AppComponent implements AfterViewInit, OnDestroy {
  @ViewChild('mapEl', { static: true }) mapEl!: ElementRef<HTMLDivElement>;

  question = '';
  readonly exampleQuestions = [
    'Find schools near me',
    'Hospitals within 2 km',
    'Pharmacies nearby',
    'Banks near me'
  ];

  readonly minRadius = MIN_RADIUS;
  readonly maxRadius = MAX_RADIUS;
  readonly radiusStep = 100;
  readonly legend: LegendItem[] = [
    ...Object.entries(CATEGORY_COLORS).map(([label, color]) => ({ label, color })),
    { label: 'Search location', color: SEARCH_COLOR, ring: true }
  ];

  autoRadius = true;
  radius = 1000;
  lastUsedRadius: number | null = null;

  loading = false;
  error: string | null = null;
  locating = false;
  locationError: string | null = null;
  locationWarning: string | null = null;
  answer: string | null = null;
  places: Place[] = [];
  steps: AgentStep[] = [];
  stepsOpen = false;
  searchLat = DEFAULT_LAT;
  searchLon = DEFAULT_LON;
  hasSearched = false;

  private lastQuestion: string | null = null;
  private lastSubmittedRadius: number | null = null;
  private map?: L.Map;
  private searchMarker?: L.CircleMarker;
  private resultLayer = L.layerGroup();
  private radiusCircle?: L.Circle;
  private markers: L.CircleMarker[] = [];
  private resizeObserver?: ResizeObserver;
  private readonly onWindowResize = (): void => {
    this.map?.invalidateSize();
  };

  constructor(private readonly askService: AskService) {}

  ngAfterViewInit(): void {
    this.initMap();
  }

  ngOnDestroy(): void {
    window.removeEventListener('resize', this.onWindowResize);
    this.resizeObserver?.disconnect();
    this.map?.remove();
  }

  get circleRadius(): number | null {
    return this.autoRadius ? this.lastUsedRadius : this.radius;
  }

  get radiusLabel(): string {
    return this.autoRadius ? 'Auto' : this.formatRadius(this.radius);
  }

  formatRadius(meters: number): string {
    if (!Number.isFinite(meters)) return '';
    return `${Math.round(meters).toLocaleString()} m`;
  }

  formatStepTime(seconds: number): string {
    if (!Number.isFinite(seconds) || seconds < 0) return '';
    if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
    return `${seconds.toFixed(2)} s`;
  }

  formatStepArgs(args: Record<string, unknown> | undefined): string {
    if (!args) return '';
    const entries = Object.entries(args).filter(([key]) => key !== 'lat' && key !== 'lon');
    return entries
      .map(([key, value]) => `${key}=${typeof value === 'string' ? value : JSON.stringify(value)}`)
      .join(', ');
  }

  submit(questionText?: string): void {
    const q = (questionText ?? this.question).trim();
    if (!q || this.loading) return;

    this.loading = true;
    this.error = null;
    this.answer = null;
    this.steps = [];
    this.stepsOpen = false;
    this.hasSearched = true;
    this.lastQuestion = q;
    this.lastSubmittedRadius = this.autoRadius ? null : this.radius;

    const lat = this.searchLat;
    const lon = this.searchLon;
    const radius = this.autoRadius ? undefined : this.radius;

    this.askService
      .ask(q, lat, lon, radius)
      .pipe(finalize(() => (this.loading = false)))
      .subscribe({
        next: (res) => this.handleResponse(res, lat, lon),
        error: (err: unknown) => {
          console.error('Ask request failed', err);
          this.error = 'Could not get an answer. Make sure the API is running on localhost:8000 and try again.';
          this.places = [];
          this.steps = [];
          this.clearResults();
        }
      });
  }

  useExample(example: string): void {
    this.question = example;
    this.submit();
  }

  goToCurrentLocation(): void {
    if (this.locating) return;

    this.locationError = null;
    this.locationWarning = null;

    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      this.locationError = 'Geolocation is not available in this browser. Click the map to set a location.';
      return;
    }

    this.locating = true;
    navigator.geolocation.getCurrentPosition(
      (position: GeolocationPosition) => {
        this.locating = false;
        const lat = position.coords.latitude;
        const lon = position.coords.longitude;

        this.searchLat = lat;
        this.searchLon = lon;
        this.searchMarker?.setLatLng([lat, lon]);
        this.drawCircle(this.circleRadius);
        if (this.map) {
          this.map.setView([lat, lon], this.map.getZoom(), { animate: false });
        }

        if (
          lat < DATA_AREA_MIN_LAT || lat > DATA_AREA_MAX_LAT ||
          lon < DATA_AREA_MIN_LON || lon > DATA_AREA_MAX_LON
        ) {
          this.locationWarning = 'Your current location is outside our data area (Howrah), so results may be empty.';
        }

        if (this.lastQuestion && !this.loading) {
          this.submit(this.lastQuestion);
        }
      },
      (err: GeolocationPositionError) => {
        this.locating = false;
        switch (err.code) {
          case 1: // PERMISSION_DENIED
            this.locationError = 'Location permission denied. Allow location access in your browser settings, or click the map to set a location.';
            break;
          case 3: // TIMEOUT
            this.locationError = 'Timed out getting your current location after 10 seconds. Please try again, or click the map to set a location.';
            break;
          default: // POSITION_UNAVAILABLE (2) or other
            this.locationError = 'Your current location is unavailable. Check that location services are enabled and try again, or click the map to set a location.';
            break;
        }
      },
      { enableHighAccuracy: true, timeout: 10000 }
    );
  }

  onRadiusInput(value: number): void {
    const next = Number(value);
    if (!Number.isFinite(next)) return;
    this.radius = Math.min(Math.max(Math.round(next), MIN_RADIUS), MAX_RADIUS);
    if (!this.autoRadius) {
      this.drawCircle(this.circleRadius);
      this.fitToResultsAndCircle();
    }
  }

  onRadiusChange(): void {
    if (this.autoRadius || this.loading || !this.lastQuestion) return;
    if (this.radius === this.lastSubmittedRadius) return;
    this.submit(this.lastQuestion);
  }

  onAutoChange(auto: boolean): void {
    this.autoRadius = auto;
    this.drawCircle(this.circleRadius);
    this.fitToResultsAndCircle();
  }

  selectPlace(index: number): void {
    const place = this.places[index];
    const marker = this.markers[index];
    if (!place || !marker || !this.map) return;
    this.map.setView([place.lat, place.lon], Math.max(this.map.getZoom(), 16));
    marker.openPopup();
  }

  displayName(place: Place): string {
    const name = place.name?.trim();
    return name ? name : 'Unnamed place';
  }

  formatDistance(meters: number): string {
    if (!Number.isFinite(meters)) return '';
    if (meters >= 1000) return `${(meters / 1000).toFixed(2)} km`;
    return `${Math.round(meters)} m`;
  }

  categoryColor(category: string): string {
    return CATEGORY_COLORS[category] ?? DEFAULT_CATEGORY_COLOR;
  }

  private handleResponse(res: AskResponse, queryLat: number, queryLon: number): void {
    this.answer = res?.answer ?? null;
    this.places = Array.isArray(res?.places) ? res.places : [];
    this.steps = Array.isArray(res?.steps) ? res.steps : [];
    const usedRadius = res?.tool_args?.radius;
    if (typeof usedRadius === 'number' && Number.isFinite(usedRadius) && usedRadius > 0) {
      const clamped = Math.min(Math.max(Math.round(usedRadius), MIN_RADIUS), MAX_RADIUS);
      this.lastUsedRadius = clamped;
      this.radius = clamped;
    } else {
      this.lastUsedRadius = null;
    }
    this.renderResults(queryLat, queryLon, this.circleRadius);
  }

  private initMap(): void {
    this.map = L.map(this.mapEl.nativeElement, {
      center: [this.searchLat, this.searchLon],
      zoom: DEFAULT_ZOOM
    });

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(this.map);

    this.resultLayer.addTo(this.map);

    this.searchMarker = L.circleMarker([this.searchLat, this.searchLon], {
      radius: 8,
      color: SEARCH_COLOR,
      weight: 3,
      fillColor: '#ffffff',
      fillOpacity: 1,
      className: 'search-marker'
    }).addTo(this.map);
    this.searchMarker.bindTooltip('Search location');
    this.searchMarker.bindPopup(this.makeTextPopup('Search location. Click the map to move it.'));

    this.map.on('click', (e: L.LeafletMouseEvent) => {
      this.searchLat = e.latlng.lat;
      this.searchLon = e.latlng.lng;
      this.locationError = null;
      this.locationWarning = null;
      this.searchMarker?.setLatLng(e.latlng);
      this.radiusCircle?.setLatLng(e.latlng);
    });

    window.addEventListener('resize', this.onWindowResize);
    if (typeof ResizeObserver !== 'undefined') {
      this.resizeObserver = new ResizeObserver(() => this.map?.invalidateSize());
      this.resizeObserver.observe(this.mapEl.nativeElement);
    }
    // Ensure correct sizing after initial layout.
    setTimeout(() => this.map?.invalidateSize(), 0);
  }

  private renderResults(queryLat: number, queryLon: number, radius: number | null): void {
    this.clearResults();
    this.drawCircle(radius, [queryLat, queryLon]);

    this.places.forEach((place, index) => {
      if (!Number.isFinite(place.lat) || !Number.isFinite(place.lon)) return;
      const latlng: L.LatLngExpression = [place.lat, place.lon];
      const color = this.categoryColor(place.category);
      const marker = L.circleMarker(latlng, {
        radius: 8,
        color: '#ffffff',
        weight: 2,
        fillColor: color,
        fillOpacity: 0.95,
        className: 'result-marker'
      });
      marker.bindTooltip(`${this.displayName(place)} (${place.category})`);
      marker.bindPopup(this.makePlacePopup(place, color));
      marker.on('click', () => {
        // keep selection in sync when marker is clicked directly
        const el = document.querySelector(`[data-result-index="${index}"]`);
        el?.classList.add('selected');
        document.querySelectorAll('.result-item.selected').forEach((node) => {
          if (node !== el) node.classList.remove('selected');
        });
      });
      marker.addTo(this.resultLayer);
      this.markers.push(marker);
    });

    this.fitToResultsAndCircle([queryLat, queryLon]);
  }

  private drawCircle(radius: number | null, center: L.LatLngExpression = [this.searchLat, this.searchLon]): void {
    if (this.radiusCircle) {
      this.resultLayer.removeLayer(this.radiusCircle);
      this.radiusCircle = undefined;
    }
    if (radius === null || !Number.isFinite(radius) || radius <= 0) return;
    this.radiusCircle = L.circle(center, {
      radius,
      color: CIRCLE_COLOR,
      weight: 2,
      fillColor: '#3b82f6',
      fillOpacity: 0.08
    }).addTo(this.resultLayer);
    this.radiusCircle.bringToBack();
  }

  private fitToResultsAndCircle(center: L.LatLngExpression = [this.searchLat, this.searchLon]): void {
    if (!this.map) return;
    if (!this.radiusCircle && this.markers.length === 0 && this.places.length === 0) {
      this.map.setView(center, this.map.getZoom());
      return;
    }

    const bounds = L.latLngBounds([center]);
    if (this.radiusCircle) {
      bounds.extend(this.radiusCircle.getBounds());
    }
    this.markers.forEach((marker) => bounds.extend(marker.getLatLng()));
    this.places.forEach((place) => {
      if (Number.isFinite(place.lat) && Number.isFinite(place.lon)) {
        bounds.extend([place.lat, place.lon]);
      }
    });
    if (bounds.isValid()) {
      this.map.fitBounds(bounds, { padding: [30, 30], maxZoom: 16 });
    }
  }

  private clearResults(): void {
    this.resultLayer.clearLayers();
    this.radiusCircle = undefined;
    this.markers = [];
  }

  private makePlacePopup(place: Place, color: string): HTMLElement {
    const container = document.createElement('div');
    container.className = 'place-popup';

    const title = document.createElement('strong');
    title.textContent = this.displayName(place);
    container.appendChild(title);

    const meta = document.createElement('div');
    const dot = document.createElement('span');
    dot.className = 'popup-dot';
    dot.style.backgroundColor = color;
    meta.appendChild(dot);
    meta.appendChild(document.createTextNode(`${place.category} · ${this.formatDistance(place.distance_m)}`));
    container.appendChild(meta);

    return container;
  }

  private makeTextPopup(message: string): HTMLElement {
    const container = document.createElement('div');
    container.textContent = message;
    return container;
  }
}
