import { TestBed, fakeAsync, tick } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import * as L from 'leaflet';
import { AppComponent } from './app.component';

describe('AppComponent', () => {
  let httpMock: HttpTestingController;
  let originalGeoDescriptor: PropertyDescriptor | undefined;
  let mockGetCurrentPosition: jasmine.Spy;

  function mockGeolocation(): jasmine.Spy {
    mockGetCurrentPosition = jasmine.createSpy('getCurrentPosition');
    originalGeoDescriptor = Object.getOwnPropertyDescriptor(navigator, 'geolocation');
    Object.defineProperty(navigator, 'geolocation', {
      configurable: true,
      value: { getCurrentPosition: mockGetCurrentPosition }
    });
    return mockGetCurrentPosition;
  }

  function restoreGeolocation(): void {
    if (originalGeoDescriptor) {
      Object.defineProperty(navigator, 'geolocation', originalGeoDescriptor);
      originalGeoDescriptor = undefined;
    } else {
      delete (navigator as unknown as Record<string, unknown>)['geolocation'];
    }
  }

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [AppComponent],
      providers: [provideHttpClient(), provideHttpClientTesting()]
    }).compileComponents();
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    restoreGeolocation();
    httpMock.verify();
  });

  it('should create the app', () => {
    const fixture = TestBed.createComponent(AppComponent);
    const app = fixture.componentInstance;
    expect(app).toBeTruthy();
  });

  it('should render the heading', () => {
    const fixture = TestBed.createComponent(AppComponent);
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('h1')?.textContent).toContain('Map Assistant');
  });

  it('should render the radius slider and category legend', () => {
    const fixture = TestBed.createComponent(AppComponent);
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    const slider = compiled.querySelector('input[type="range"]') as HTMLInputElement;
    expect(slider.min).toBe('100');
    expect(slider.max).toBe('10000');
    expect(slider.step).toBe('100');
    expect(slider.disabled).toBeTrue();
    expect(compiled.querySelectorAll('.legend-item').length).toBe(7);
  });

  it('omits radius in Auto mode and re-runs only on slider release', fakeAsync(() => {
    const fixture = TestBed.createComponent(AppComponent);
    const app = fixture.componentInstance;
    fixture.detectChanges();
    tick();

    app.question = 'Find schools near me';
    app.submit();
    const first = httpMock.expectOne((req) => req.url === '/ask');
    expect(first.request.params.has('radius')).toBeFalse();
    first.flush({
      answer: 'Showing 1 school result(s) within 5000 m.',
      tool_args: { category: 'school', radius: 5000 },
      places: [{ name: 'A School', category: 'school', lat: 22.596, lon: 88.264, distance_m: 25 }]
    });
    fixture.detectChanges();
    expect(app.lastUsedRadius).toBe(5000);
    expect(app.radius).toBe(5000);

    app.onAutoChange(false);
    app.onRadiusInput(2000);
    httpMock.expectNone((req) => req.url === '/ask');
    expect(app.circleRadius).toBe(2000);

    app.onRadiusChange();
    const second = httpMock.expectOne((req) => req.url === '/ask');
    expect(second.request.params.get('q')).toBe('Find schools near me');
    expect(second.request.params.get('radius')).toBe('2000');
    second.flush({
      answer: 'Showing 0 school result(s) within 2000 m.',
      tool_args: { category: 'school', radius: 2000 },
      places: []
    });
    tick();
  }));

  it('renders the Go to my current location button on the map', () => {
    const fixture = TestBed.createComponent(AppComponent);
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    const btn = compiled.querySelector('.map-wrap .locate-btn') as HTMLButtonElement;
    expect(btn).not.toBeNull();
    expect(btn.textContent?.trim()).toBe('Go to my current location');
  });

  it('requests high accuracy with 10s timeout, replaces clicked location and re-runs last question', fakeAsync(() => {
    const getPos = mockGeolocation();
    const fixture = TestBed.createComponent(AppComponent);
    const app = fixture.componentInstance;
    fixture.detectChanges();
    tick();
    const map = (app as unknown as { map: L.Map }).map;

    // Run an initial question, then move location by clicking the map.
    app.question = 'Find schools near me';
    app.submit();
    const initial = httpMock.expectOne((req) => req.url === '/ask');
    initial.flush({ answer: 'Schools', tool_args: { category: 'school', radius: 2000 }, places: [] });
    tick();

    map.fire('click', { latlng: L.latLng(22.61, 88.28) });
    expect(app.searchLat).toBeCloseTo(22.61, 5);
    expect(app.searchLon).toBeCloseTo(88.28, 5);

    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    const btn = compiled.querySelector('.locate-btn') as HTMLButtonElement;
    btn.click();
    fixture.detectChanges();

    expect(app.locating).toBeTrue();
    expect(btn.disabled).toBeTrue();
    expect(btn.textContent).toContain('Locating');
    expect(compiled.querySelector('.location-loading')).not.toBeNull();
    expect(getPos).toHaveBeenCalledTimes(1);
    const options = getPos.calls.mostRecent().args[2];
    expect(options).toEqual({ enableHighAccuracy: true, timeout: 10000 });

    const success = getPos.calls.mostRecent().args[0] as PositionCallback;
    success({ coords: { latitude: 22.58, longitude: 88.3 } } as GeolocationPosition);
    fixture.detectChanges();

    expect(app.locating).toBeFalse();
    expect(app.searchLat).toBe(22.58);
    expect(app.searchLon).toBe(88.3);
    expect(app.locationError).toBeNull();
    expect(app.locationWarning).toBeNull();

    const marker = (app as unknown as { searchMarker: L.CircleMarker }).searchMarker;
    expect(marker.getLatLng().lat).toBe(22.58);
    expect(marker.getLatLng().lng).toBe(88.3);
    expect(map.getCenter().lat).toBeCloseTo(22.58, 3);
    expect(map.getCenter().lng).toBeCloseTo(88.3, 3);

    const rerun = httpMock.expectOne((req) => req.url === '/ask');
    expect(rerun.request.params.get('q')).toBe('Find schools near me');
    expect(Number(rerun.request.params.get('lat'))).toBe(22.58);
    expect(Number(rerun.request.params.get('lon'))).toBe(88.3);
    rerun.flush({ answer: 'Schools nearby', tool_args: { category: 'school', radius: 2000 }, places: [] });
    tick();
  }));

  it('keeps previous location and shows clear messages for permission denied, unavailable and timeout', fakeAsync(() => {
    const getPos = mockGeolocation();
    const fixture = TestBed.createComponent(AppComponent);
    const app = fixture.componentInstance;
    fixture.detectChanges();
    tick();
    const map = (app as unknown as { map: L.Map }).map;
    const marker = (app as unknown as { searchMarker: L.CircleMarker }).searchMarker;

    map.fire('click', { latlng: L.latLng(22.6, 88.27) });
    const prevLat = app.searchLat;
    const prevLon = app.searchLon;
    const prevCenter = map.getCenter();

    const cases: Array<{ code: number; fragment: string }> = [
      { code: 1, fragment: 'permission' },
      { code: 2, fragment: 'unavailable' },
      { code: 3, fragment: '10 seconds' }
    ];

    for (const c of cases) {
      app.locationError = null;
      app.goToCurrentLocation();
      expect(app.locating).toBeTrue();
      const failure = getPos.calls.mostRecent().args[1] as PositionErrorCallback;
      failure({ code: c.code } as GeolocationPositionError);
      fixture.detectChanges();

      expect(app.locating).toBeFalse();
      expect(app.locationError).toBeTruthy();
      expect(app.locationError!.toLowerCase()).toContain(c.fragment);
      expect(app.searchLat).toBe(prevLat);
      expect(app.searchLon).toBe(prevLon);
      expect(marker.getLatLng().lat).toBe(prevLat);
      expect(map.getCenter().lat).toBe(prevCenter.lat);
      const errBox = (fixture.nativeElement as HTMLElement).querySelector('.location-error');
      expect(errBox?.textContent?.toLowerCase()).toContain(c.fragment);
    }

    httpMock.expectNone((req) => req.url === '/ask');
  }));

  it('warns when current location is outside the data area and keeps click-to-select working', fakeAsync(() => {
    const getPos = mockGeolocation();
    const fixture = TestBed.createComponent(AppComponent);
    const app = fixture.componentInstance;
    fixture.detectChanges();
    tick();
    const map = (app as unknown as { map: L.Map }).map;

    app.goToCurrentLocation();
    const success = getPos.calls.mostRecent().args[0] as PositionCallback;
    success({ coords: { latitude: 19.076, longitude: 72.8777 } } as GeolocationPosition);
    fixture.detectChanges();

    expect(app.locating).toBeFalse();
    expect(app.searchLat).toBe(19.076);
    expect(app.searchLon).toBe(72.8777);
    expect(app.locationWarning).toContain('results may be empty');
    expect((fixture.nativeElement as HTMLElement).querySelector('.location-warning')).not.toBeNull();
    expect(map.getCenter().lat).toBeCloseTo(19.076, 3);

    // Click-to-select still works and replaces the location (and clears warning).
    map.fire('click', { latlng: L.latLng(22.6, 88.28) });
    fixture.detectChanges();
    expect(app.searchLat).toBe(22.6);
    expect(app.searchLon).toBe(88.28);
    expect(app.locationWarning).toBeNull();

    httpMock.expectNone((req) => req.url === '/ask');
  }));

  it('handles missing geolocation support without changing location', fakeAsync(() => {
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: undefined });
    const fixture = TestBed.createComponent(AppComponent);
    const app = fixture.componentInstance;
    fixture.detectChanges();
    tick();

    const prevLat = app.searchLat;
    app.goToCurrentLocation();
    expect(app.locating).toBeFalse();
    expect(app.locationError).toBeTruthy();
    expect(app.searchLat).toBe(prevLat);
  }));
});
