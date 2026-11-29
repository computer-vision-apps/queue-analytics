import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import bundled from '../../public/queue-analytics.model.json';
import { LanguagePicker } from '../components/LanguagePicker';
import { ContentProvider } from './ContentProvider';

afterEach(() => {
  localStorage.clear();
  document.documentElement.dir = 'ltr';
  vi.restoreAllMocks();
});

it('[CON-01] switches direction and retains the selected locale', async () => {
  const model = { ...bundled, locales: { ...bundled.locales,
    ar: { name: 'العربية', dir: 'rtl', messages: { ...bundled.locales.en.messages, 'app.title': 'طابور' } } } };
  const fetchCopy = vi.fn<typeof fetch>().mockImplementation(() =>
    Promise.resolve(new Response(JSON.stringify(model))));
  const user = userEvent.setup();
  localStorage.setItem('queue-analytics.locale', 'en');
  const mounted = renderFixture(fetchCopy);
  const picker = await screen.findByRole('combobox', { name: 'Language' });
  await user.selectOptions(picker, 'ar');
  await waitFor(() => expect(document.documentElement).toHaveAttribute('dir', 'rtl'));
  expect(document.title).toBe('طابور');
  expect(localStorage.getItem('queue-analytics.locale')).toBe('ar');
  mounted.unmount();
  renderFixture(fetchCopy);
  expect(await screen.findByRole('combobox', { name: 'Language' })).toHaveValue('ar');
});


function renderFixture(fetchCopy: typeof fetch) {
  return render(<ContentProvider fetchImpl={fetchCopy}><LanguagePicker /></ContentProvider>);
}
