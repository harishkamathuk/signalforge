import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ScenarioInventory } from '@/components/workstation/ScenarioPages';
import { fixtureProvider, hasDisagreement } from '@/research/provider';
import { DECISIONS } from '@/research/fixtures';

describe('scenario inventory presentation', () => {
  it('matches independent authored-template counts, not economic results', async () => {
    const inventories = await fixtureProvider.getInventory('btc-momentum-v0');
    const { container } = render(<ScenarioInventory inventories={inventories} />);
    const expected = [
      ['Reference OHLC', [24, 24, 16, 8, 8, 8, 0]],
      ['Reference OLHC', [24, 24, 8, 0, 8, 16, 0]],
      ['Adverse OHLC', [24, 16, 16, 8, 8, 0, 8]],
      ['Adverse OLHC', [24, 16, 8, 0, 8, 8, 8]],
    ] as const;
    for (const [label, values] of expected) {
      const card = screen.getByRole('article', { name: label });
      expect(Array.from(card.querySelectorAll('dd')).slice(0, 7).map((cell) => cell.textContent)).toEqual(values.map(String));
      expect(within(card).getAllByText('unavailable', { exact: true })).toHaveLength(4);
    }
    expect(container.querySelectorAll('article')).toHaveLength(4);
    expect(DECISIONS.filter(hasDisagreement)).toHaveLength(24);
    expect(new Set(DECISIONS.filter(hasDisagreement).map((row) => row.templateId)).size).toBe(3);
  });
  it('does not convert absent inventory to zero', async () => {
    const inventories = await fixtureProvider.getInventory('btc-momentum-v0');
    render(<ScenarioInventory inventories={inventories.slice(0, 1)} />);
    const missing = screen.getByRole('article', { name: 'Adverse OLHC' });
    expect(within(missing).getAllByText('unavailable', { exact: true })).toHaveLength(11);
    expect(within(missing).queryByText('0', { exact: true })).not.toBeInTheDocument();
  });
});
