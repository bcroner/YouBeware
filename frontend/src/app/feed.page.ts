import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, StoryCard, explain } from './api';
import { StoryItem } from './parts';

@Component({
  imports: [FormsModule, RouterLink, StoryItem],
  template: `
    <h1 class="intro">Independent journalists. Every source listed, every correction kept.</h1>
    <div class="tools row between">
      <nav class="kinds" aria-label="Kind of story">
        @for (k of kinds; track k.value) {
          <a routerLink="/" [queryParams]="{ kind: k.value || null, q: q() || null }" [class.here]="(kind() || '') === k.value"
            [attr.aria-current]="(kind() || '') === k.value ? 'true' : null">{{ k.label }}</a>
        }
      </nav>
      <form role="search" (ngSubmit)="search()">
        <label class="sr" for="q">Search titles, summaries and journalists</label>
        <input id="q" name="q" type="search" [(ngModel)]="words" />
        <button class="button quiet">Search</button>
      </form>
    </div>
    @for (story of stories(); track story.slug; let first = $first) {
      <app-item [story]="story" [lead]="first && !q() && !kind()" />
    }
    @if (problem()) { <p class="bad">{{ problem() }}</p> }
    @else if (loaded() && !stories().length) {
      <p style="margin-top: 1.5rem">
        @if (q() || kind()) { Nothing matches. <a routerLink="/">See every story</a> }
        @else { No stories yet. <a routerLink="/newsroom">Apply to publish the first one</a> }
      </p>
    }
    @if (more()) { <p style="margin-top: 1.5rem"><button type="button" class="button quiet" (click)="load(page + 1)">Show older stories</button></p> }
  `,
})
export class FeedPage {
  private api = inject(Api);
  private router = inject(Router);
  q = input<string>();
  kind = input<string>();
  kinds = [
    { value: '', label: 'Everything' }, { value: 'report', label: 'Reports' },
    { value: 'analysis', label: 'Analysis' }, { value: 'opinion', label: 'Opinion' },
  ];
  words = signal('');
  stories = signal<StoryCard[]>([]);
  more = signal(false);
  loaded = signal(false);
  problem = signal('');
  page = 1;
  private latest = 0;

  constructor() {
    effect(() => {
      this.words.set(this.q() ?? '');
      this.kind();
      untracked(() => this.load(1));
    });
  }

  search() {
    this.router.navigate(['/'], { queryParams: { q: this.words().trim() || null, kind: this.kind() || null } });
  }

  async load(page: number) {
    const turn = ++this.latest; // a slow answer to an old search must not replace a newer one
    try {
      const got = await this.api.get<{ stories: StoryCard[]; more: boolean }>('stories', { page, q: this.q() ?? '', kind: this.kind() ?? '' });
      if (turn !== this.latest) return;
      this.stories.update((old) => (page === 1 ? got.stories : [...old, ...got.stories]));
      this.more.set(got.more);
      this.page = page;
      this.problem.set('');
    } catch (error) {
      if (turn === this.latest) this.problem.set(explain(error));
    }
    this.loaded.set(true);
  }
}
