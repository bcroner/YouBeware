import { Component, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { Api, explain, fieldErrors } from './api';

@Component({
  imports: [FormsModule],
  template: `
    <div class="narrow stack">
      <h1>{{ joining() ? 'Create an account' : 'Sign in' }}</h1>
      <form class="stack" (ngSubmit)="go()">
        <div>
          <label for="username">Username</label>
          @if (joining()) { <p class="hint">Shown beside any challenge you post.</p> }
          <input id="username" name="username" autocomplete="username" autocapitalize="none" required [(ngModel)]="username" />
          <p class="bad">{{ fields()['username'] }}</p>
        </div>
        @if (joining()) {
          <div>
            <label for="email">Email</label>
            <input id="email" name="email" type="email" autocomplete="email" required [(ngModel)]="email" />
            <p class="bad">{{ fields()['email'] }}</p>
          </div>
        }
        <div>
          <label for="password">Password</label>
          @if (joining()) { <p class="hint">At least 8 characters, and not a common one.</p> }
          <input id="password" name="password" type="password" [autocomplete]="joining() ? 'new-password' : 'current-password'" required [(ngModel)]="password" />
          <p class="bad">{{ fields()['password'] }}</p>
        </div>
        <p role="alert" class="bad">{{ problem() }}</p>
        <button class="button" [disabled]="busy()">{{ joining() ? 'Create account' : 'Sign in' }}</button>
      </form>
      <p>
        {{ joining() ? 'Already have an account?' : 'New here?' }}
        <button type="button" class="plain" (click)="joining.set(!joining()); problem.set(''); fields.set({})">{{ joining() ? 'Sign in' : 'Create an account' }}</button>
      </p>
    </div>
  `,
})
export class SignInPage {
  private api = inject(Api);
  private router = inject(Router);
  next = input<string>();
  joining = signal(false);
  username = signal('');
  email = signal('');
  password = signal('');
  busy = signal(false);
  problem = signal('');
  fields = signal<Record<string, string>>({});

  async go() {
    this.busy.set(true);
    this.problem.set('');
    this.fields.set({});
    const body = { username: this.username(), password: this.password(), ...(this.joining() ? { email: this.email() } : {}) };
    try {
      await this.api.send('POST', this.joining() ? 'auth/register' : 'auth/login', body);
      await this.api.refresh();
      const next = this.next() ?? '/';
      // Only ever go to a page on this site.
      this.router.navigateByUrl(/^\/(?![/\\])/.test(next) ? next : '/');
    } catch (error) {
      this.fields.set(fieldErrors(error));
      if (!Object.keys(this.fields()).length) this.problem.set(explain(error));
    }
    this.busy.set(false);
  }
}
