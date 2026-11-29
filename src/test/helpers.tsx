import { render, type RenderResult } from '@testing-library/react';
import type { ReactNode } from 'react';
import { ContentProvider } from '../content/ContentProvider';

export function renderWithContent(node: ReactNode): RenderResult {
  return render(<ContentProvider>{node}</ContentProvider>);
}
