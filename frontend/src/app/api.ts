import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';

export type Kind = 'report' | 'analysis' | 'opinion';
export interface StoryRecord { sources: number; corrections: number; challenges_open: number; challenges_answered: number; }
export interface StoryCard {
  slug: string; kind: Kind; status: 'draft' | 'published' | 'removed'; title: string; summary: string; price_mg: number;
  published_at: string | null; record: StoryRecord;
  journalist: { slug: string; name: string; monthly_price_mg: number; can_earn: boolean };
}
export interface Source { kind: string; description: string; url: string; why_anonymous: string; }
export interface MediaItem { id: number; caption: string; content_type: string; sha256: string; }
export interface StoryFull extends StoryCard {
  readable: boolean; mine: boolean; body: string | null; video_url: string | null; media: MediaItem[]; sources: Source[];
  conflicts: string; reply_sought: string; version: number; removed_reason?: string;
}
export interface Version {
  number: number; reason: string; label: string; note: string; created_at: string; hash: string; title: string; body: string | null;
}
export interface Challenge {
  id: number; reader: string; claim: string; evidence: string; evidence_url: string; version: number; status: string; label: string;
  answer: string; created_at: string; answered_at: string | null; can_answer: boolean;
}
export interface Me {
  user: { username: string; is_staff: boolean; balance_mg: number; journalist: { slug: string; status: string } | null } | null;
  site: { journalist_cut_bps: number; subscription_days: number };
}

export const KINDS: Record<Kind, string> = { report: 'Report', analysis: 'Analysis', opinion: 'Opinion' };
export const SOURCE_KINDS: Record<string, string> = {
  document: 'Document', on_record: 'Named person, on the record', first_hand: 'Seen or filmed by the journalist',
  data: 'Data', anonymous: 'Anonymous person',
};

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  readonly me = signal<Me>({ user: null, site: { journalist_cut_bps: 0, subscription_days: 30 } });
  readonly user = computed(() => this.me().user);

  get<T>(path: string, params: Record<string, string | number> = {}) {
    return firstValueFrom(this.http.get<T>('/api/' + path, { params }));
  }
  send<T>(method: 'POST' | 'PUT' | 'PATCH' | 'DELETE', path: string, body: unknown = {}) {
    return firstValueFrom(this.http.request<T>(method, '/api/' + path, { body }));
  }
  async refresh() {
    this.me.set(await this.get<Me>('auth/me'));
  }
}

/** One sentence a person can act on. */
export function explain(error: unknown): string {
  if (error instanceof HttpErrorResponse) {
    if (error.status === 0) return 'The site did not answer. Check your connection and try again.';
    if (error.status === 429) return 'Too many tries. Wait a minute, then try again.';
    if (typeof error.error?.detail === 'string') return error.error.detail;
  }
  return 'Something went wrong on the site. Try again in a moment.';
}

/** The form fields the server objected to, with its reason for each. */
export function fieldErrors(error: unknown): Record<string, string> {
  const fields = error instanceof HttpErrorResponse ? error.error?.fields : null;
  const first = (v: unknown): string =>
    v && typeof v === 'object' ? Object.values(v).map(first).find(Boolean) ?? '' : String(v ?? '');
  return Object.fromEntries(Object.entries(fields ?? {}).map(([k, v]) => [k, first(v)]));
}
