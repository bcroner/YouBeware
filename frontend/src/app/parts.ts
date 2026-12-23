import { DatePipe } from '@angular/common';
import { Component, Pipe, PipeTransform, computed, inject, input, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { HttpErrorResponse } from '@angular/common/http';
import { Api, KINDS, StoryCard, StoryRecord, explain } from './api';

@Pipe({ name: 'gold' })
export class GoldPipe implements PipeTransform {
  transform(mg: number) {
    return Math.abs(mg) >= 1000
      ? (mg / 1000).toLocaleString('en-US', { maximumFractionDigits: 3 }) + ' g'
      : mg.toLocaleString('en-US') + ' mg';
  }
}

@Component({
  selector: 'app-record',
  template: `
    <ul class="record">
      <li><span>Sources listed</span><b>{{ of().sources }}</b></li>
      <li><span>Corrections</span><b>{{ of().corrections }}</b></li>
      <li><span>Challenges answered</span><b>{{ of().challenges_answered }}</b></li>
      @if (of().challenges_open) {
        <li class="beware"><span>Unanswered</span><b>{{ of().challenges_open }}</b></li>
      }
    </ul>
  `,
})
export class RecordStrip {
  of = input.required<StoryRecord>();
}

@Component({
  selector: 'app-item',
  imports: [RouterLink, DatePipe, GoldPipe, RecordStrip],
  template: `
    <article class="item" [class.lead]="lead()">
      <div>
        <h2><a [routerLink]="['/story', story().slug]">{{ story().title }}</a></h2>
        <p class="summary">{{ story().summary }}</p>
        <p class="byline">
          {{ kinds[story().kind] }} by <a [routerLink]="['/journalist', story().journalist.slug]">{{ story().journalist.name }}</a>,
          {{ story().published_at | date: 'MMMM d, y' }}. {{ story().price_mg ? (story().price_mg | gold) + ' of gold' : 'Free' }}.
        </p>
      </div>
      <app-record [of]="story().record" />
    </article>
  `,
})
export class StoryItem {
  story = input.required<StoryCard>();
  lead = input(false);
  kinds = KINDS;
}

/** Shows what will be paid and who gets it, then pays once. */
@Component({
  selector: 'app-pay',
  imports: [FormsModule, RouterLink, GoldPipe],
  template: `
    @if (!open()) {
      <button type="button" class="button" [class.quiet]="quiet()" (click)="start()">{{ label() }}</button>
    } @else {
      <form class="panel stack" (ngSubmit)="pay()">
        @if (!price()) {
          <div>
            <label for="amount">Amount in milligrams of gold</label>
            <input id="amount" class="amount" name="amount" type="number" min="1" step="1" required
              [ngModel]="typed()" (ngModelChange)="typed.set($event); renew()" />
          </div>
        }
        <p>
          You pay {{ amount() | gold }} of gold. {{ name() }} gets {{ theirs() | gold }}.
          @if (terms()) { {{ terms() }} }
          <span class="muted">Your account holds {{ balance() | gold }}.</span>
        </p>
        @if (amount() > balance()) {
          <p class="bad">You need {{ amount() - balance() | gold }} more. <a routerLink="/wallet">See how to add gold</a></p>
        }
        <div class="row">
          <button class="button" [disabled]="busy() || amount() < 1 || amount() > balance()">Pay {{ amount() | gold }}</button>
          <button type="button" class="button quiet" (click)="open.set(false)">Cancel</button>
        </div>
      </form>
    }
    <p role="status" [class.bad]="problem()" [class.good]="!problem()">{{ problem() || done() }}</p>
  `,
})
export class Pay {
  private api = inject(Api);
  private router = inject(Router);
  label = input.required<string>();
  path = input.required<string>();
  name = input.required<string>();
  price = input(0);
  terms = input('');
  thanks = input('Paid.');
  quiet = input(false);
  paid = output<void>();

  open = signal(false);
  busy = signal(false);
  typed = signal<number | null>(50);
  problem = signal('');
  done = signal('');
  private key = crypto.randomUUID();

  amount = computed(() => this.price() || Math.floor(this.typed() ?? 0));
  balance = computed(() => this.api.user()?.balance_mg ?? 0);
  // Same rounding as the server: fractions go to the journalist.
  theirs = computed(() => {
    const cut = 10000 - this.api.me().site.journalist_cut_bps;
    return this.amount() - Math.floor((this.amount() * cut) / 10000);
  });

  start() {
    if (!this.api.user()) {
      this.router.navigate(['/sign-in'], { queryParams: { next: this.router.url } });
      return;
    }
    this.renew();
    this.problem.set('');
    this.done.set('');
    this.open.set(true);
  }

  renew() {
    this.key = crypto.randomUUID();
  }

  async pay() {
    if (this.busy()) return;
    this.busy.set(true);
    this.problem.set('');
    try {
      await this.api.send('POST', this.path(), { milligrams: this.amount(), key: this.key });
      this.open.set(false);
      this.done.set(this.thanks());
      this.paid.emit();
    } catch (error) {
      this.problem.set(explain(error));
      // A refusal is final, so the next try is a new payment. If the connection
      // dropped we cannot know, so keep the key: trying again cannot charge twice.
      if (error instanceof HttpErrorResponse && error.status === 402) this.renew();
    }
    this.busy.set(false);
    this.api.refresh().catch(() => undefined);
  }
}
