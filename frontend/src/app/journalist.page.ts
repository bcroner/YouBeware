import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { Title } from '@angular/platform-browser';
import { RouterLink } from '@angular/router';
import { Api, StoryCard, explain } from './api';
import { GoldPipe, Pay, StoryItem } from './parts';

interface Person {
  slug: string; name: string; username: string; beat: string; bio: string; funding: string; status: string; can_earn: boolean;
  monthly_price_mg: number; subscribed: boolean; renews: boolean; stories: StoryCard[];
  record: { stories: number; corrections: number; challenges_open: number; challenges_stands: number; challenges_corrected: number; removed: number };
}

@Component({
  imports: [GoldPipe, Pay, StoryItem, RouterLink],
  template: `
    @if (problem()) { <h1>This profile could not be opened</h1><p style="margin-top: 1rem">{{ problem() }} <a routerLink="/">See the latest stories</a></p> }
    @if (person(); as p) {
      <div class="story">
        <header><h1>{{ p.name }}</h1><p class="standfirst">{{ p.beat }}</p></header>
        <div class="stack">
          @if (p.status === 'suspended') { <p class="note"><b>Suspended.</b> {{ p.name }} cannot publish or be paid at the moment.</p> }
          <p class="prose" style="white-space: pre-line">{{ p.bio }}</p>
          <div><h3>Who pays for this work</h3><p style="white-space: pre-line">{{ p.funding }}</p></div>
          @if (p.can_earn && api.user()?.username !== p.username) {
            @if (p.subscribed) {
              <p>You subscribe to {{ p.name }}.
                @if (p.renews) { <button type="button" class="plain" (click)="cancel(p.slug)">Cancel renewal</button> }
                @else { It will not renew. <button type="button" class="plain" (click)="resume(p)">Turn renewal back on</button> }
              </p>
            } @else if (p.monthly_price_mg) {
              <app-pay label="Subscribe for {{ p.monthly_price_mg | gold }}" [price]="p.monthly_price_mg" [name]="p.name" [path]="'payments/journalists/' + p.slug + '/subscribe'"
                terms="You can read all their paid stories, and it renews every {{ api.me().site.subscription_days }} days until you cancel." thanks="Subscribed." (paid)="load()" />
            }
            <app-pay label="Send a tip" [quiet]="true" [name]="p.name" [path]="'payments/journalists/' + p.slug + '/tip'" thanks="Tip sent." />
          }
        </div>
        <aside class="section">
          <h2>Track record</h2>
          <ul class="record">
            <li><span>Stories published</span><b>{{ p.record.stories }}</b></li>
            <li><span>Corrections made</span><b>{{ p.record.corrections }}</b></li>
            <li><span>Challenges they stand by</span><b>{{ p.record.challenges_stands }}</b></li>
            <li><span>Challenges that led to a correction</span><b>{{ p.record.challenges_corrected }}</b></li>
            <li><span>Stories removed by editors</span><b>{{ p.record.removed }}</b></li>
            @if (p.record.challenges_open) { <li class="beware"><span>Unanswered</span><b>{{ p.record.challenges_open }}</b></li> }
          </ul>
        </aside>
      </div>
      <section style="margin-top: 3rem; border-top: 3px solid var(--ink)">
        <h2 class="sr">Stories</h2>
        @for (s of p.stories; track s.slug) { <app-item [story]="s" /> } @empty { <p style="margin-top: 1rem">Nothing published yet.</p> }
      </section>
    }
  `,
})
export class JournalistPage {
  api = inject(Api);
  private title = inject(Title);
  slug = input.required<string>();
  person = signal<Person | null>(null);
  problem = signal('');

  constructor() {
    effect(() => { this.slug(); untracked(() => this.load()); });
  }

  async load() {
    try {
      const person = await this.api.get<Person>('journalists/' + this.slug());
      this.title.setTitle(person.name + ' | YouBeware');
      this.person.set(person);
      this.problem.set('');
    } catch (error) { this.person.set(null); this.problem.set(explain(error)); }
  }

  async cancel(slug: string) {
    await this.api.send('DELETE', `payments/journalists/${slug}/subscribe`);
    await this.load();
  }

  async resume(p: Person) {
    await this.api.send('POST', `payments/journalists/${p.slug}/subscribe`, { milligrams: p.monthly_price_mg, key: crypto.randomUUID() });
    await this.load();
  }
}
