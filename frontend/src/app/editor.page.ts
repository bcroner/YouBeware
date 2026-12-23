import { Component, ElementRef, computed, effect, inject, input, signal, untracked, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Api, KINDS, Kind, MediaItem, SOURCE_KINDS, Source, explain, fieldErrors } from './api';

interface Draft {
  kind: Kind; title: string; summary: string; body: string; video_url: string; sources: Source[]; conflicts: string;
  reply_sought: string; original_work: boolean; price_mg: number;
}
interface Saved extends Draft { slug: string; status: string; removed_reason: string; missing: Record<string, string>; media: MediaItem[]; }

@Component({
  imports: [FormsModule, RouterLink],
  template: `
    <div class="narrow stack" style="max-width: 760px">
      <p><a routerLink="/newsroom">Newsroom</a></p>
      <h1>{{ live() ? 'Correct or update' : saved() ? 'Edit draft' : 'New story' }}</h1>
      @if (saved()?.status === 'removed') { <p class="note"><b>An editor removed this story.</b> {{ saved()!.removed_reason }}</p> }
      @else if (ready()) {
      @if (live()) { <p class="note">This story is public. Your changes become a new version, and readers can still see the old one.</p> }
      <form class="stack" (ngSubmit)="live() ? revise() : save()">
        <fieldset class="row"><legend>Kind</legend>
          @for (k of kinds; track k[0]) { <label class="check"><input type="radio" name="kind" [value]="k[0]" [(ngModel)]="d.kind" />{{ k[1] }}</label> }
        </fieldset>
        <div><label for="title">Headline</label><input id="title" name="title" maxlength="200" required [(ngModel)]="d.title" /><p class="bad">{{ errors()['title'] }}</p></div>
        <div><label for="summary">Summary</label><p class="hint">Everyone sees this, even if the story is paid.</p>
          <textarea id="summary" name="summary" maxlength="600" [(ngModel)]="d.summary"></textarea><p class="bad">{{ errors()['summary'] }}</p></div>
        <div><label for="body">Story</label><p class="hint">Leave an empty line between paragraphs.</p>
          <textarea id="body" class="long" name="body" [(ngModel)]="d.body"></textarea><p class="bad">{{ errors()['body'] }}</p></div>
        <div><label for="video">Video link</label><p class="hint">YouTube videos play on the page. Other links open in a new tab.</p>
          <input id="video" name="video" type="url" [(ngModel)]="d.video_url" /><p class="bad">{{ errors()['video_url'] }}</p></div>

        <fieldset class="stack"><legend style="font: 700 1.75rem/1.1 var(--sign-face)">Sources</legend>
          @for (s of d.sources; track s; let i = $index) {
            <div class="claim stack">
              <div><label [for]="'sk' + i">Source {{ i + 1 }}</label>
                <select [id]="'sk' + i" [name]="'sk' + i" [(ngModel)]="s.kind">@for (k of sourceKinds; track k[0]) { <option [value]="k[0]">{{ k[1] }}</option> }</select></div>
              <div><label [for]="'sd' + i">What or who it is</label><input [id]="'sd' + i" [name]="'sd' + i" maxlength="500" [(ngModel)]="s.description" /></div>
              @if (s.kind === 'anonymous') { <div><label [for]="'sw' + i">Why they are anonymous, and how they know</label><input [id]="'sw' + i" [name]="'sw' + i" maxlength="500" [(ngModel)]="s.why_anonymous" /></div> }
              <div><label [for]="'su' + i">Link, if there is one</label><input [id]="'su' + i" [name]="'su' + i" type="url" [(ngModel)]="s.url" /></div>
              <button type="button" class="plain" (click)="d.sources.splice(i, 1)">Remove source {{ i + 1 }}</button>
            </div>
          }
          <button type="button" class="button quiet" (click)="d.sources.push({ kind: 'document', description: '', url: '', why_anonymous: '' })">Add a source</button>
          <p class="bad">{{ errors()['sources'] }}</p>
        </fieldset>

        <div><label for="reply">The other side</label><p class="hint">How did you ask the people in this story for their account, and what did they say?</p>
          <textarea id="reply" name="reply" [(ngModel)]="d.reply_sought"></textarea><p class="bad">{{ errors()['reply_sought'] }}</p></div>
        <div><label for="conflicts">Conflicts of interest</label><p class="hint">Money, family, politics or work that touches this story. Write “None” if there are none.</p>
          <textarea id="conflicts" name="conflicts" [(ngModel)]="d.conflicts"></textarea><p class="bad">{{ errors()['conflicts'] }}</p></div>

        @if (!live()) {
          <div><label for="price">Price in milligrams of gold</label><p class="hint">Use 0 to make it free.</p>
            <input id="price" class="amount" name="price" type="number" min="0" step="1" [(ngModel)]="d.price_mg" /><p class="bad">{{ errors()['price_mg'] }}</p></div>
          <div><label class="check"><input type="checkbox" name="original" [(ngModel)]="d.original_work" />This is my own original work</label><p class="bad">{{ errors()['original_work'] }}</p></div>
          <div class="row"><button class="button" [class.quiet]="saved()">Save draft</button>
            @if (saved()) { <button type="button" class="button" (click)="publish()">Publish</button> <button type="button" class="plain" (click)="discard()">{{ sure() ? 'Yes, delete it for good' : 'Delete draft' }}</button> }</div>
        } @else {
          <fieldset class="row"><legend>This is</legend>
            <label class="check"><input type="radio" name="reason" value="correction" [(ngModel)]="reason" />A correction: something was wrong</label>
            <label class="check"><input type="radio" name="reason" value="update" [(ngModel)]="reason" />An update: there is more to say</label></fieldset>
          <div><label for="note">What changed, and why</label><textarea id="note" name="note" maxlength="1000" required [(ngModel)]="note"></textarea><p class="bad">{{ errors()['note'] }}</p></div>
          <button class="button">Publish {{ reason === 'correction' ? 'correction' : 'update' }}</button>
        }
        <p role="status" [class.bad]="problem()" [class.good]="!problem()">{{ problem() || done() }}</p>
      </form>

      @if (saved(); as s) {
        <section class="section"><h2>Pictures and video</h2>
          @if (live()) { <p class="hint">New files appear once you publish a correction or an update.</p> }
          @for (m of s.media; track m.id) { <p>{{ m.caption }} <span class="muted">({{ m.content_type }})</span> <button type="button" class="plain" (click)="removeMedia(m.id)">Remove</button></p> }
          <form class="stack" (ngSubmit)="upload()">
            <div><label for="file">File</label><p class="hint">JPEG, PNG, WebP, MP4 or WebM. Your own work only.</p><input #file id="file" type="file" accept="image/jpeg,image/png,image/webp,video/mp4,video/webm" /></div>
            <div><label for="caption">What it shows</label><input id="caption" name="caption" maxlength="300" [(ngModel)]="caption" /></div>
            <button class="button quiet" [disabled]="uploading()">{{ uploading() ? 'Uploading' : 'Upload' }}</button>
            <p role="alert" class="bad">{{ fileProblem() }}</p>
          </form>
        </section>
        @if (live()) {
          <section class="section"><h2>Price</h2>
            <form class="stack" (ngSubmit)="setPrice()"><div><label for="price">Milligrams of gold</label><input id="price" class="amount" name="price" type="number" min="0" step="1" [(ngModel)]="d.price_mg" /></div>
              <button class="button quiet">Change price</button></form></section>
        }
      }
      }
    </div>
  `,
})
export class EditorPage {
  private api = inject(Api);
  private router = inject(Router);
  slug = input<string>();
  file = viewChild<ElementRef<HTMLInputElement>>('file');
  kinds = Object.entries(KINDS);
  sourceKinds = Object.entries(SOURCE_KINDS);

  d: Draft = this.blank();
  saved = signal<Saved | null>(null);
  ready = signal(false);
  live = computed(() => this.saved()?.status === 'published');
  errors = signal<Record<string, string>>({});
  problem = signal('');
  fileProblem = signal('');
  done = signal('');
  sure = signal(false);
  uploading = signal(false);
  caption = signal('');
  reason = 'correction';
  note = '';

  constructor() {
    effect(() => {
      const slug = this.slug();
      untracked(() => { if (!slug) this.ready.set(true); else if (this.saved()?.slug !== slug) this.open(slug); });
    });
  }

  private blank(): Draft {
    return { kind: 'report', title: '', summary: '', body: '', video_url: '', sources: [], conflicts: '', reply_sought: '', original_work: false, price_mg: 0 };
  }

  private async open(slug: string) {
    await this.attempt(async () => this.take(await this.api.get<Saved>('newsroom/stories/' + slug)));
    this.ready.set(!!this.saved());
  }

  private take(story: Saved) {
    this.saved.set(story);
    const { kind, title, summary, body, video_url, sources, conflicts, reply_sought, original_work, price_mg } = story;
    this.d = { kind, title, summary, body, video_url, sources, conflicts, reply_sought, original_work, price_mg };
  }

  private async attempt(work: () => Promise<void>) {
    this.errors.set({});
    this.problem.set('');
    this.done.set('');
    try { await work(); return true; }
    catch (error) { this.errors.set(fieldErrors(error)); this.problem.set(explain(error)); return false; }
  }

  save() {
    return this.attempt(async () => {
      const old = this.saved();
      this.take(old ? await this.api.send<Saved>('PATCH', 'newsroom/stories/' + old.slug, this.d) : await this.api.send<Saved>('POST', 'newsroom/stories', this.d));
      this.done.set('Draft saved.');
      if (!old) this.router.navigate(['/newsroom', this.saved()!.slug], { replaceUrl: true });
    });
  }

  async publish() {
    if (!(await this.save())) return;
    await this.attempt(async () => {
      const slug = this.saved()!.slug;
      await this.api.send('POST', `newsroom/stories/${slug}/publish`);
      this.router.navigate(['/story', slug]);
    });
  }

  revise() {
    return this.attempt(async () => {
      const { price_mg: _price, original_work: _original, ...changes } = this.d;
      const slug = this.saved()!.slug;
      await this.api.send('POST', `newsroom/stories/${slug}/versions`, { ...changes, reason: this.reason, note: this.note });
      this.router.navigate(['/story', slug]);
    });
  }

  async discard() {
    if (!this.sure()) { this.sure.set(true); return; }
    await this.attempt(async () => {
      await this.api.send('DELETE', 'newsroom/stories/' + this.saved()!.slug);
      this.router.navigate(['/newsroom']);
    });
  }

  setPrice() {
    return this.attempt(async () => {
      await this.api.send('PUT', `newsroom/stories/${this.saved()!.slug}/price`, { price_mg: this.d.price_mg });
      this.done.set('Price changed.');
    });
  }

  // Uploads touch only the file list, so unsaved writing in the form is kept.
  async upload() {
    const chosen = this.file()?.nativeElement;
    const form = new FormData();
    if (chosen?.files?.[0]) form.append('file', chosen.files[0]);
    form.append('caption', this.caption());
    this.fileProblem.set('');
    this.uploading.set(true);
    try {
      const { media } = await this.api.send<Saved>('POST', `newsroom/stories/${this.saved()!.slug}/media`, form);
      this.saved.update((s) => s && { ...s, media });
      this.caption.set('');
      if (chosen) chosen.value = '';
    } catch (error) { this.fileProblem.set(explain(error)); }
    this.uploading.set(false);
  }

  async removeMedia(id: number) {
    this.fileProblem.set('');
    try {
      await this.api.send('DELETE', 'newsroom/media/' + id);
      this.saved.update((s) => s && { ...s, media: s.media.filter((m) => m.id !== id) });
    } catch (error) { this.fileProblem.set(explain(error)); }
  }
}
