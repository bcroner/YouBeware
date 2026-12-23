import { HttpErrorResponse } from '@angular/common/http';
import { explain, fieldErrors } from './api';
import { GoldPipe } from './parts';
import { youtubeId } from './story.page';

describe('youtubeId', () => {
  it('finds the id in every usual address', () => {
    for (const url of ['https://www.youtube.com/watch?v=abcdefghijk&t=3', 'https://youtu.be/abcdefghijk', 'https://m.youtube.com/shorts/abcdefghijk'])
      expect(youtubeId(url)).toBe('abcdefghijk');
  });
  it('refuses anything else, because the result is trusted in an iframe', () => {
    for (const url of ['https://youtube.com.evil.example/watch?v=abcdefghijk', 'https://youtu.be/../../evil1234', 'https://youtube.com/watch?v="onload=x', 'nonsense', null])
      expect(youtubeId(url)).toBeNull();
  });
});

describe('GoldPipe', () => {
  it('keeps every milligram', () => {
    const gold = new GoldPipe();
    expect(gold.transform(999)).toBe('999 mg');
    expect(gold.transform(1001)).toBe('1.001 g');
    expect(gold.transform(-2500)).toBe('-2.5 g');
  });
});

describe('errors', () => {
  it('shows the server sentence and the nested field reasons', () => {
    const error = new HttpErrorResponse({ status: 400, error: { detail: 'Fix this.', fields: { sources: [{}, { url: ['Bad link.'] }] } } });
    expect(explain(error)).toBe('Fix this.');
    expect(fieldErrors(error)).toEqual({ sources: 'Bad link.' });
  });
});
