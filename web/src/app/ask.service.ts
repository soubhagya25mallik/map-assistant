import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { AskResponse } from './models';

@Injectable({ providedIn: 'root' })
export class AskService {
  constructor(private readonly http: HttpClient) {}

  ask(question: string, lat: number, lon: number, radius?: number): Observable<AskResponse> {
    let params = new HttpParams()
      .set('q', question)
      .set('lat', lat)
      .set('lon', lon);
    if (radius !== undefined) {
      params = params.set('radius', radius);
    }
    return this.http.get<AskResponse>('/ask', { params });
  }
}
