import { fireEvent, render, screen, within } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { DecisionDetail } from '@/components/workstation/DecisionDetail';
import { DecisionList, type BrowserFilters } from '@/components/workstation/DecisionList';
import { DECISIONS } from '@/research/fixtures';
import { filterDecisions, getScenario } from '@/research/provider';
import { resolveDecision } from '@/research/selection';
import type { ScenarioOutcome } from '@/signalforge/types';

// jsdom has no real canvas. Verify the scenario reaching the chart boundary;
// browser validation must separately exercise Lightweight Charts.
vi.mock('@/components/explorer/ScenarioPriceChart', () => ({
  ScenarioPriceChart: ({ outcome }: { outcome: ScenarioOutcome }) =>
    <output data-testid="chart-input">{outcome.assumptions.profile} {outcome.assumptions.path} {outcome.outcomeReason}</output>,
}));

function BrowserHarness() {
  const [selectedId, setSelectedId] = useState('S02');
  const [scenario, setScenario] = useState(() => getScenario('reference-ohlc'));
  const [filters, setFilters] = useState<BrowserFilters>({ q: '', outcome: 'all', scenario: 'reference-ohlc', from: '', until: '', sort: 'newest' });
  const rows = filterDecisions(DECISIONS, {
    query: filters.q, outcome: filters.outcome, scenario: getScenario(filters.scenario).id,
    from: filters.from, to: filters.until, sort: filters.sort,
  });
  const selected = resolveDecision(rows, selectedId);
  return <>
    <DecisionList decisions={rows} total={DECISIONS.length} selectedId={selected?.id ?? ''}
      filters={filters} onSelect={setSelectedId} onFilters={(next) => setFilters((previous) => ({ ...previous, ...next }))} />
    {selected && <DecisionDetail decision={selected} selected={scenario} onScenario={setScenario} />}
  </>;
}

describe('workstation components', () => {
  it('updates scenario outcome and timeline together', () => {
    render(<BrowserHarness />);
    expect(screen.getByTestId('chart-input')).toHaveTextContent('REFERENCE OHLC TARGET');
    fireEvent.click(screen.getByRole('button', { name: 'View Reference OLHC' }));
    expect(screen.getByTestId('chart-input')).toHaveTextContent('REFERENCE OLHC STOP');
    expect(screen.getByRole('button', { name: 'View Reference OLHC' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.change(screen.getByRole('textbox', { name: 'Search decisions' }), { target: { value: 'F1' } });
    fireEvent.click(screen.getByRole('button', { name: 'View Adverse OHLC' }));
    expect(screen.getByTestId('chart-input')).toHaveTextContent('ADVERSE OHLC BLOCKED');
    expect(within(screen.getByRole('region', { name: 'Decision timeline' })).getByText('BLOCKED', { exact: true, selector: 'span.font-mono' })).toBeInTheDocument();
  });

  it('handles search, adjacent navigation and empty results', () => {
    render(<BrowserHarness />);
    const next = screen.getByRole('button', { name: 'Next decision' });
    expect(next).toBeEnabled();
    fireEvent.click(next);
    expect(screen.getByRole('button', { name: 'Select decision S02' })).toHaveAttribute('aria-pressed', 'false');
    fireEvent.change(screen.getByRole('textbox', { name: 'Search decisions' }), { target: { value: 'no-such-decision' } });
    expect(screen.getByText('No matching decisions')).toBeInTheDocument();
    expect(screen.queryByTestId('chart-input')).not.toBeInTheDocument();
    expect(next).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
    expect(screen.getByTestId('chart-input')).toBeInTheDocument();
  });
});
