import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Api, explain } from './api';
import { GoldPipe } from './parts';

interface Wallet {
  balance_mg: number; account_id: number;
  entries: { id: number; label: string; about: string | null; offer_id: number | null; milligrams: number; balance_after: number; created_at: string }[];
  subscriptions: { slug: string; name: string; price_mg: number; paid_until: string; renews: boolean; ended_because: string }[];
  stories: { slug: string; title: string }[];
  withdrawals: { id: number; milligrams: number; status: string; requested_at: string }[];
  blocked: string[];
}

@Component({
  imports: [DatePipe, FormsModule, RouterLink, GoldPipe],
  template: `
    <h1 class="sr">Wallet</h1>
    @if (wallet(); as w) {
      <p class="balance">{{ w.balance_mg | gold }}</p>
      <p class="muted">of gold in account {{ w.account_id }}</p>
      <div class="story" style="margin-top: 2rem">
        <div class="stack">
          <section>
            <h2>Activity</h2>
            @if (w.entries.length) {
              <div class="scroll"><table>
                <thead><tr><th>Date</th><th>What</th><th class="num">Gold</th><th class="num">Balance</th></tr></thead>
                <tbody>
                  @for (e of w.entries; track e.id) {
                    <tr>
                      <td style="white-space: nowrap">{{ e.created_at | date: 'MMM d, y' }}</td>
                      <td>{{ e.label }}@if (e.about) {<span class="muted">: {{ e.about }}</span>}</td>
                      <td class="num">{{ e.milligrams > 0 ? '+' : '' }}{{ e.milligrams | gold }}</td>
                      <td class="num">{{ e.balance_after | gold }}</td>
                    </tr>
                  }
                </tbody>
              </table></div>
            } @else { <p>Nothing yet. Add gold to buy stories, subscribe or tip.</p> }
          </section>
          @if (w.stories.length) {
            <section><h2>Your stories</h2>
              <ul class="sources">@for (s of w.stories; track s.slug) { <li><a [routerLink]="['/story', s.slug]">{{ s.title }}</a></li> }</ul>
            </section>
          }
        </div>
        <aside>
          <section class="section"><h3>Add gold</h3><p>Deliver gold to the vault and quote account {{ w.account_id }}. Your balance goes up once an editor records the receipt.</p></section>
          <section class="section">
            <h3>Withdraw gold</h3>
            <form class="stack" (ngSubmit)="withdraw()">
              <div><label for="mg">Milligrams</label><input id="mg" class="amount" name="mg" type="number" min="1" step="1" required [(ngModel)]="amount" /></div>
              <button class="button quiet">Request withdrawal</button>
            </form>
            @for (x of w.withdrawals; track x.id) {
              <p>{{ x.milligrams | gold }}, {{ x.status }} @if (x.status === 'requested') { <button type="button" class="plain" (click)="act('POST', 'payments/withdrawals/' + x.id + '/cancel')">Cancel</button> }</p>
            }
          </section>
          @if (w.subscriptions.length) {
            <section class="section"><h3>Subscriptions</h3>
              @for (s of w.subscriptions; track s.slug) {
                <p><a [routerLink]="['/journalist', s.slug]">{{ s.name }}</a>, {{ s.price_mg | gold }}.
                  @if (s.renews) { Renews {{ s.paid_until | date: 'MMMM d' }}. <button type="button" class="plain" (click)="act('DELETE', 'payments/journalists/' + s.slug + '/subscribe')">Cancel</button> }
                  @else { Ends {{ s.paid_until | date: 'MMMM d' }}. {{ s.ended_because }} }
                </p>
              }
            </section>
          }
          <section class="section">
            <h3>Blocked</h3>
            <p>You and anyone you block cannot pay each other.</p>
            @for (name of w.blocked; track name) { <p>{{ name }} <button type="button" class="plain" (click)="act('DELETE', 'payments/blocks/' + name)">Unblock</button></p> }
            <form class="stack" (ngSubmit)="block()">
              <div><label for="who">Username</label><input id="who" name="who" autocapitalize="none" required [(ngModel)]="who" /></div>
              <button class="button quiet">Block</button>
            </form>
          </section>
          <p role="alert" class="bad">{{ problem() }}</p>
        </aside>
      </div>
    } @else { <p class="bad">{{ problem() }}</p> }
  `,
})
export class WalletPage {
  private api = inject(Api);
  wallet = signal<Wallet | null>(null);
  problem = signal('');
  amount = signal<number | null>(null);
  who = signal('');

  constructor() { this.load(); }

  async load() {
    try { this.wallet.set(await this.api.get<Wallet>('payments/wallet')); }
    catch (error) { this.problem.set(explain(error)); }
  }

  async act(method: 'POST' | 'PUT' | 'DELETE', path: string, body: object = {}) {
    this.problem.set('');
    try {
      await this.api.send(method, path, body);
      await Promise.all([this.load(), this.api.refresh()]);
      return true;
    } catch (error) { this.problem.set(explain(error)); return false; }
  }

  async withdraw() {
    if (await this.act('POST', 'payments/withdrawals', { milligrams: this.amount() })) this.amount.set(null);
  }

  async block() {
    if (await this.act('PUT', 'payments/blocks/' + encodeURIComponent(this.who().trim()))) this.who.set('');
  }
}
