import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';

@Component({
  imports: [RouterLink],
  template: `<h1>There is no page here</h1><p style="margin-top: 1rem"><a routerLink="/">See the latest stories</a></p>`,
})
export class MissingPage {}
