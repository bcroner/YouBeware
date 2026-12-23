import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, StoryCard, explain, fieldErrors } from './api';
import { GoldPipe } from './parts';

interface Room {
  journalist: null | {
    slug: string; status: string; label: string; editor_note: string; name: string; beat: string; bio: string; funding: string;
    work_samples: string; monthly_price_mg: number;
  };
  business_forms: { value: number; label: string }[];
  earned_mg: number; stories: StoryCard[]; waiting: { id: number; claim: string; slug: string; title: string }[];
}

@Component({
  imports: [DatePipe, FormsModule, RouterLink, GoldPipe],
  template: `
    <p role="alert" class="bad">{{ problem() }}</p>
    @if (room(); as r) {
      @if (!r.journalist || r.journalist.status === 'pending' || r.journalist.status === 'declined') {
        <div class="narrow stack">
          <h1>{{ r.journalist ? 'Your application' : 'Apply to publish' }}</h1>
          @if (r.journalist; as j) {
            <div class="note"><p><b>{{ j.label }}.</b> {{ j.status === 'pending' ? 'You can write drafts while you wait.' : 'You can change your application and send it again.' }}</p>
              @if (j.editor_note) { <p>{{ j.editor_note }}</p> }</div>
            <p><a class="button" routerLink="/newsroom/new">Write a draft</a></p>
          } @else { <p>An editor reads every application. We look for original work of your own, whatever your views.</p> }
          <form class="stack" (ngSubmit)="apply()">
            @for (f of fields; track f.name) {
              <div>
                <label [for]="f.name">{{ f.label }}</label>
                @if (f.hint) { <p class="hint">{{ f.hint }}</p> }
                @if (f.long) { <textarea [id]="f.name" [name]="f.name" required [(ngModel)]="form[f.name]"></textarea> }
                @else { <input [id]="f.name" [name]="f.name" maxlength="80" required [(ngModel)]="form[f.name]" /> }
                <p class="bad">{{ errors()[f.name] }}</p>
              </div>
            }
            <div>
              <label for="business_form">Who gets paid</label>
              <select id="business_form" name="business_form" [(ngModel)]="form['business_form']">
                @for (b of r.business_forms; track b.value) { <option [ngValue]="b.value">{{ b.label }}</option> }
              </select>
            </div>
            <button class="button">{{ r.journalist ? 'Update application' : 'Send application' }}</button>
          </form>
        </div>
      } @else {
        <div class="row between"><h1>Newsroom</h1><a class="button" routerLink="/newsroom/new">Write a story</a></div>
        @if (r.journalist.status === 'suspended') { <p class="note" style="margin-top: 1rem"><b>Your account is suspended.</b> {{ r.journalist.editor_note }}</p> }
        <div class="story" style="margin-top: 2rem">
          <div class="stack">
            @if (r.waiting.length) {
              <section><h2>Challenges to answer</h2>
                @for (c of r.waiting; track c.id) { <div class="claim open" style="margin-top: .8rem"><blockquote>{{ c.claim }}</blockquote><a [routerLink]="['/story', c.slug]" fragment="challenges">Answer on “{{ c.title }}”</a></div> }
              </section>
            }
            <section><h2>Your stories</h2>
              <div class="scroll"><table>
                <thead><tr><th>Story</th><th>Status</th><th class="num">Price</th></tr></thead>
                <tbody>
                  @for (s of r.stories; track s.slug) {
                    <tr><td><a [routerLink]="s.status === 'draft' ? ['/newsroom', s.slug] : ['/story', s.slug]">{{ s.title }}</a></td>
                      <td>{{ s.status === 'published' ? 'Published ' + (s.published_at | date: 'MMM d') : s.status === 'draft' ? 'Draft' : 'Removed' }}</td>
                      <td class="num">{{ s.price_mg ? (s.price_mg | gold) : 'Free' }}</td></tr>
                  } @empty { <tr><td colspan="3">Nothing here yet. Write your first story.</td></tr> }
                </tbody>
              </table></div>
            </section>
          </div>
          <aside>
            <section class="section"><h3>Earned so far</h3><p class="balance" style="font-size: 2.6rem">{{ r.earned_mg | gold }}</p><p><a routerLink="/wallet">Withdraw it from your wallet</a></p></section>
            <section class="section"><h3>Public profile</h3><p><a [routerLink]="['/journalist', r.journalist.slug]">See it as readers do</a></p>
              <form class="stack" (ngSubmit)="saveProfile()">
                <div><label for="beat">What you cover</label><input id="beat" name="beat" maxlength="80" [(ngModel)]="form['beat']" /></div>
                <div><label for="bio">About you</label><textarea id="bio" name="bio" [(ngModel)]="form['bio']"></textarea></div>
                <div><label for="funding">Who pays for your work</label><textarea id="funding" name="funding" [(ngModel)]="form['funding']"></textarea></div>
                <div><label for="monthly">Subscription price in milligrams</label><p class="hint">For {{ api.me().site.subscription_days }} days. Use 0 to offer none.</p>
                  <input id="monthly" class="amount" name="monthly" type="number" min="0" step="1" [(ngModel)]="form['monthly_price_mg']" /></div>
                <button class="button quiet">Save profile</button><p role="status" class="good">{{ saved() }}</p>
              </form>
            </section>
          </aside>
        </div>
      }
    }
  `,
})
export class NewsroomPage {
  api = inject(Api);
  room = signal<Room | null>(null);
  problem = signal('');
  saved = signal('');
  errors = signal<Record<string, string>>({});
  form: Record<string, string | number> = { business_form: 1 };
  fields = [
    { name: 'name', label: 'Your byline', hint: '', long: false },
    { name: 'beat', label: 'What you cover', hint: '', long: false },
    { name: 'bio', label: 'About you', hint: 'Shown on your profile.', long: true },
    { name: 'funding', label: 'Who pays for your work', hint: 'Name any employer, sponsor, party or campaign. Shown on your profile.', long: true },
    { name: 'work_samples', label: 'Links to your work', hint: 'Only editors see these.', long: true },
  ];

  constructor() { this.load(); }

  async load() {
    try {
      const room = await this.api.get<Room>('newsroom');
      if (room.journalist) {
        const { name, beat, bio, funding, work_samples, monthly_price_mg } = room.journalist;
        this.form = { ...this.form, name, beat, bio, funding, work_samples, monthly_price_mg };
      }
      this.room.set(room);
    } catch (error) { this.problem.set(explain(error)); }
  }

  async apply() {
    this.errors.set({});
    this.problem.set('');
    try {
      const { monthly_price_mg: _unused, ...application } = this.form;
      await this.api.send('POST', 'newsroom/application', application);
      await Promise.all([this.load(), this.api.refresh()]);
      window.scrollTo(0, 0);
    } catch (error) { this.errors.set(fieldErrors(error)); this.problem.set(explain(error)); }
  }

  async saveProfile() {
    this.saved.set('');
    this.problem.set('');
    const { beat, bio, funding, monthly_price_mg } = this.form;
    try { await this.api.send('PATCH', 'newsroom/profile', { beat, bio, funding, monthly_price_mg }); this.saved.set('Profile saved.'); }
    catch (error) { this.problem.set(explain(error)); }
  }
}
