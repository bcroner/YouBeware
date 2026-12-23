import { Component, inject } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Api } from './api';
import { GoldPipe } from './parts';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, GoldPipe],
  template: `
    <div class="masthead">
      <div class="wrap">
        <a class="wordmark" routerLink="/">YouBeware</a>
        <nav aria-label="Main">
          <a routerLink="/rules" routerLinkActive="here">How it works</a>
          @if (api.user(); as user) {
            <a routerLink="/newsroom" routerLinkActive="here">Newsroom</a>
            <a routerLink="/wallet" routerLinkActive="here">Wallet, {{ user.balance_mg | gold }}</a>
            @if (user.is_staff) { <a href="/admin/">Editors</a> }
            <button type="button" class="plain" style="text-decoration: none; font-weight: 600" (click)="leave()">Sign out</button>
          } @else {
            <a routerLink="/sign-in" routerLinkActive="here">Sign in</a>
          }
        </nav>
      </div>
    </div>
    <main class="wrap"><router-outlet /></main>
    <footer>
      <div class="wrap small muted">
        Payments are in gold and cleared by <a href="https://github.com/bcroner/NOMGR">NOMGR</a>.
        YouBeware is free software: <a href="https://github.com/bcroner/YouBeware">read the source</a>.
      </div>
    </footer>
  `,
})
export class App {
  api = inject(Api);
  private router = inject(Router);

  async leave() {
    await this.api.send('POST', 'auth/logout');
    await this.api.refresh();
    this.router.navigateByUrl('/');
  }
}
