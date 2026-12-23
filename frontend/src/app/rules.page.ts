import { Component, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api } from './api';

@Component({
  imports: [RouterLink],
  template: `
    <h1>How it works</h1>
    <div class="prose stack" style="margin-top: 1.5rem">
      <p>YouBeware publishes independent journalists. We do not tell them what to think, and we do not promise you they are right. We make their work easy to check.</p>
      <h2>What every story must show</h2>
      <p>Journalists confirm that the work is their own and disclose any conflict of interest. A report also lists its sources and says how the people in it were asked for their side. An anonymous source needs a stated reason.</p>
      <h2>Nothing changes quietly</h2>
      <p>A published story cannot be edited or deleted by its author. A fix becomes a new version with a note saying what changed. Each version carries a fingerprint of the one before, so altering an old one would show.</p>
      <h2>You can challenge a claim</h2>
      <p>If you can read a story, you can dispute what it says, in public. The journalist answers in public. Until they do, the story is marked in yellow.</p>
      <h2>Money buys no attention</h2>
      <p>Stories appear newest first. Prices, tips and sales have no effect on the order, and there is no advertising. Sources, corrections and challenges are free to see, even on paid stories.</p>
      <h2>What journalists earn</h2>
      <p>They get {{ cut() }}% of every sale, subscription and tip, credited the moment you pay. Payments are in milligrams of gold and are cleared by <a href="https://github.com/bcroner/NOMGR">NOMGR</a>.</p>
      <h2>What editors do</h2>
      <p>Editors approve journalists before they publish. They cannot rewrite a story. They can remove one, and the public sees why.</p>
      <p><a class="button" routerLink="/newsroom">Apply to publish</a></p>
    </div>
  `,
})
export class RulesPage {
  private api = inject(Api);
  cut = computed(() => this.api.me().site.journalist_cut_bps / 100);
}
