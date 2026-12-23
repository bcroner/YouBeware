import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DomSanitizer, Title } from '@angular/platform-browser';
import { RouterLink } from '@angular/router';
import { Api, Challenge, KINDS, SOURCE_KINDS, StoryFull, Version, explain } from './api';
import { GoldPipe, Pay, RecordStrip } from './parts';

/** The video id if this is a YouTube address, otherwise null. */
export function youtubeId(address: string | null): string | null {
  if (!address) return null;
  try {
    const url = new URL(address);
    const host = url.hostname.replace(/^(www|m)\./, '');
    const id = host === 'youtu.be' ? url.pathname.slice(1)
      : host === 'youtube.com' ? url.searchParams.get('v') ?? url.pathname.match(/^\/(?:shorts|live|embed)\/([^/]+)/)?.[1]
      : null;
    return id && /^[\w-]{11}$/.test(id) ? id : null;
  } catch {
    return null;
  }
}

@Component({
  imports: [DatePipe, FormsModule, RouterLink, GoldPipe, Pay, RecordStrip],
  template: `
    @if (problem()) { <h1>This story could not be opened</h1><p style="margin-top: 1rem">{{ problem() }} <a routerLink="/">See the latest stories</a></p> }
    @if (story(); as s) {
      @if (s.status === 'removed') {
        <h1>{{ s.title }}</h1>
        <div class="note narrow" style="margin-top: 1.5rem"><p><b>An editor removed this story.</b></p><p>{{ s.removed_reason }}</p></div>
      } @else {
        <article class="story">
          <header>
            <h1>{{ s.title }}</h1>
            <p class="standfirst">{{ s.summary }}</p>
            <p class="byline">
              {{ kinds[s.kind] }} by <a [routerLink]="['/journalist', s.journalist.slug]">{{ s.journalist.name }}</a>,
              {{ s.published_at | date: 'MMMM d, y' }}
              @if (s.mine) { <a [routerLink]="['/newsroom', s.slug]" style="margin-left: 1rem">Correct or update</a> }
            </p>
          </header>
          <div>
            @if (s.readable) {
              @if (embed(); as src) {
                <figure class="embed">
                  <iframe title="Video for this story" referrerpolicy="strict-origin-when-cross-origin" allow="fullscreen; picture-in-picture" [src]="src"></iframe>
                </figure>
              } @else if (s.video_url) {
                <p><a [href]="s.video_url" rel="noopener nofollow" target="_blank">Watch the video for this story</a></p>
              }
              @for (m of s.media; track m.id) {
                <figure>
                  @if (m.content_type.startsWith('video')) { <video controls preload="metadata" [src]="'/api/media/' + m.id" [attr.aria-label]="m.caption"></video> }
                  @else { <img [src]="'/api/media/' + m.id" [alt]="m.caption" /> }
                  <figcaption>{{ m.caption }}</figcaption>
                </figure>
              }
              <div class="prose">@for (p of paragraphs(); track $index) { <p>{{ p }}</p> }</div>
              @if (s.journalist.can_earn && !s.mine) {
                <app-pay label="Tip {{ s.journalist.name }}" [quiet]="true" [name]="s.journalist.name" [path]="'payments/journalists/' + s.journalist.slug + '/tip'" thanks="Tip sent." />
              }
            } @else {
              <div class="stack">
                <p>The full story costs {{ s.price_mg | gold }} of gold. Its sources, corrections and challenges are open to everyone.</p>
                @if (s.journalist.can_earn) {
                  <app-pay label="Buy this story" [price]="s.price_mg" [name]="s.journalist.name" [path]="'payments/stories/' + s.slug + '/buy'" terms="The story stays yours." (paid)="load()" />
                  @if (s.journalist.monthly_price_mg) {
                    <app-pay label="Subscribe to {{ s.journalist.name }}" [quiet]="true" [price]="s.journalist.monthly_price_mg" [name]="s.journalist.name"
                      [path]="'payments/journalists/' + s.journalist.slug + '/subscribe'" [terms]="terms" (paid)="load()" />
                  }
                } @else { <p>It cannot be bought at the moment.</p> }
              </div>
            }

            <section class="section" id="challenges">
              <h2>Challenges</h2>
              @for (c of challenges(); track c.id) {
                <div class="claim" [class.open]="c.status === 'open'">
                  <p class="small muted">{{ c.reader }} disputes, in version {{ c.version }}:</p>
                  <blockquote>{{ c.claim }}</blockquote>
                  <p>{{ c.evidence }} @if (c.evidence_url) { <a [href]="c.evidence_url" rel="noopener nofollow" target="_blank">See the evidence</a> }</p>
                  @if (c.status === 'open') { <p><b>No answer yet.</b> Asked {{ c.created_at | date: 'MMMM d, y' }}.</p> }
                  @else { <p><b>{{ c.label }}.</b> {{ c.answer }}</p> }
                  @if (c.can_answer) {
                    <form class="stack" (ngSubmit)="answer(c.id)">
                      <div><label [for]="'a' + c.id">Your public answer</label><textarea [id]="'a' + c.id" name="answer" [(ngModel)]="reply"></textarea></div>
                      <div class="row">
                        <button class="button" (click)="outcome = 'stands'">I stand by it</button>
                        <button class="button quiet" (click)="outcome = 'corrected'">I have corrected it</button>
                      </div>
                    </form>
                  }
                </div>
              } @empty { <p>No one has challenged this story.</p> }
              @if (s.readable && !s.mine) {
                @if (!api.user()) { <p><a routerLink="/sign-in" [queryParams]="{ next: '/story/' + s.slug }">Sign in to challenge a claim</a></p> }
                @else if (!challenging()) { <button type="button" class="button quiet" (click)="challenging.set(true)">Challenge a claim</button> }
                @else {
                  <form class="panel stack" (ngSubmit)="challenge()">
                    <div><label for="claim">What does the story say?</label><input id="claim" name="claim" maxlength="500" required [(ngModel)]="claim" /></div>
                    <div><label for="evidence">Why is it wrong?</label><textarea id="evidence" name="evidence" maxlength="3000" required [(ngModel)]="evidence"></textarea></div>
                    <div><label for="link">Link to your evidence, if you have one</label><input id="link" name="link" type="url" [(ngModel)]="link" /></div>
                    <p class="hint">This is public, with your username.</p>
                    <div class="row"><button class="button">Post challenge</button><button type="button" class="button quiet" (click)="challenging.set(false)">Cancel</button></div>
                  </form>
                }
              }
              <p role="alert" class="bad">{{ formProblem() }}</p>
            </section>
          </div>

          <aside>
            <section class="section">
              <h2>The record</h2>
              <app-record [of]="s.record" />
            </section>
            <section class="section">
              <h3>Sources</h3>
              @if (s.sources.length) {
                <ul class="sources">
                  @for (x of s.sources; track $index) {
                    <li><b>{{ sourceKinds[x.kind] }}.</b> {{ x.description }}
                      @if (x.url) { <a [href]="x.url" rel="noopener nofollow" target="_blank">Open</a> }
                      @if (x.why_anonymous) { <span class="muted">Why anonymous: {{ x.why_anonymous }}</span> }
                    </li>
                  }
                </ul>
              } @else { <p>None listed. This is {{ s.kind === 'opinion' ? 'opinion' : 'analysis' }}.</p> }
            </section>
            @if (s.reply_sought) { <section class="section"><h3>The other side</h3><p>{{ s.reply_sought }}</p></section> }
            <section class="section"><h3>Conflicts of interest</h3><p>{{ s.conflicts }}</p></section>
            <section class="section">
              <h3>Versions</h3>
              @if (intact() === false) { <p class="bad">The stored history of this story does not match its fingerprints. Someone may have altered it.</p> }
              @for (v of versions(); track v.number) {
                <div>
                  <p style="margin: 0"><b>{{ v.label }}</b>, {{ v.created_at | date: 'MMM d, y, h:mm a' }}</p>
                  @if (v.note) { <p style="margin: 0">{{ v.note }}</p> }
                  @if (v.body !== null && v.number !== s.version) {
                    <details><summary>Read version {{ v.number }}</summary><p><b>{{ v.title }}</b></p><p style="white-space: pre-line">{{ v.body }}</p></details>
                  }
                  <p class="hash">Fingerprint {{ v.hash }}</p>
                </div>
              }
            </section>
          </aside>
        </article>
      }
    }
  `,
})
export class StoryPage {
  api = inject(Api);
  private clean = inject(DomSanitizer);
  private title = inject(Title);
  slug = input.required<string>();
  kinds = KINDS;
  sourceKinds = SOURCE_KINDS;

  story = signal<StoryFull | null>(null);
  versions = signal<Version[]>([]);
  intact = signal<boolean | null>(null);
  challenges = signal<Challenge[]>([]);
  problem = signal('');
  formProblem = signal('');
  challenging = signal(false);
  claim = signal('');
  evidence = signal('');
  link = signal('');
  reply = signal('');
  outcome = 'stands';

  paragraphs = computed(() => (this.story()?.body ?? '').split(/\n\s*\n/).filter((p) => p.trim()));
  embed = computed(() => {
    const id = youtubeId(this.story()?.video_url ?? null);
    // Safe to trust: the id is exactly 11 letters, digits, dashes or underscores.
    return id && this.clean.bypassSecurityTrustResourceUrl('https://www.youtube-nocookie.com/embed/' + id);
  });
  get terms() {
    return `You can read all their paid stories, and it renews every ${this.api.me().site.subscription_days} days until you cancel.`;
  }

  constructor() {
    effect(() => {
      this.slug();
      untracked(() => { this.story.set(null); this.load(); });
    });
  }

  async load() {
    const path = 'stories/' + this.slug();
    try {
      const story = await this.api.get<StoryFull>(path);
      this.title.setTitle(story.title + ' | YouBeware');
      if (story.status !== 'removed') {
        const [history, challenges] = await Promise.all([
          this.api.get<{ intact: boolean; versions: Version[] }>(path + '/versions'),
          this.api.get<Challenge[]>(path + '/challenges'),
        ]);
        this.versions.set(history.versions);
        this.intact.set(history.intact);
        this.challenges.set(challenges);
      }
      this.story.set(story);
      this.problem.set('');
    } catch (error) {
      this.problem.set(explain(error));
    }
  }

  async challenge() {
    await this.submit('stories/' + this.slug() + '/challenges', { claim: this.claim(), evidence: this.evidence(), evidence_url: this.link() });
  }

  async answer(id: number) {
    await this.submit(`challenges/${id}/answer`, { status: this.outcome, answer: this.reply() });
  }

  private async submit(path: string, body: object) {
    this.formProblem.set('');
    try {
      await this.api.send('POST', path, body);
      this.challenging.set(false);
      for (const field of [this.claim, this.evidence, this.link, this.reply]) field.set('');
      await this.load();
    } catch (error) {
      this.formProblem.set(explain(error));
    }
  }
}
