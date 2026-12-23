import { inject } from '@angular/core';
import { CanActivateFn, Router, Routes } from '@angular/router';
import { Api } from './api';

const signedIn: CanActivateFn = (_route, state) =>
  inject(Api).user() ? true : inject(Router).createUrlTree(['/sign-in'], { queryParams: { next: state.url } });

export const routes: Routes = [
  { path: '', title: 'YouBeware', loadComponent: () => import('./feed.page').then((m) => m.FeedPage) },
  { path: 'story/:slug', title: 'Story | YouBeware', loadComponent: () => import('./story.page').then((m) => m.StoryPage) },
  { path: 'journalist/:slug', title: 'Journalist | YouBeware', loadComponent: () => import('./journalist.page').then((m) => m.JournalistPage) },
  { path: 'rules', title: 'How it works | YouBeware', loadComponent: () => import('./rules.page').then((m) => m.RulesPage) },
  { path: 'sign-in', title: 'Sign in | YouBeware', loadComponent: () => import('./sign-in.page').then((m) => m.SignInPage) },
  { path: 'wallet', title: 'Wallet | YouBeware', canActivate: [signedIn], loadComponent: () => import('./wallet.page').then((m) => m.WalletPage) },
  { path: 'newsroom', title: 'Newsroom | YouBeware', canActivate: [signedIn], loadComponent: () => import('./newsroom.page').then((m) => m.NewsroomPage) },
  { path: 'newsroom/new', title: 'New story | YouBeware', canActivate: [signedIn], loadComponent: () => import('./editor.page').then((m) => m.EditorPage) },
  { path: 'newsroom/:slug', title: 'Edit story | YouBeware', canActivate: [signedIn], loadComponent: () => import('./editor.page').then((m) => m.EditorPage) },
  { path: '**', title: 'Not found | YouBeware', loadComponent: () => import('./missing.page').then((m) => m.MissingPage) },
];
