import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ConnectedAssurance, classifyAssurance, type AssuranceInput } from '@/components/workstation/ConnectedAssurance';
import { ConnectedFailure, type ConnectedSnapshot } from '@/research/connected-client';

const evidence: ConnectedSnapshot = {
  study: {
    study_id: 'fixture-study',
    is_start: '2025-10-31T00:00:00+00:00',
    is_end: '2026-07-01T00:00:00+00:00',
    unique_actionable: 1,
    strategy_id: null,
    strategy_version: null,
    scenarios: [],
    metadata_availability: { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' },
  },
  inventory: {
    schema: 'sf335-research-inventory-v1',
    window: 'IS',
    execution_valid: false,
    certainty: 'SCENARIO_CONDITIONED',
    unique_actionable: 1,
    lifecycle_candidates_not_chart_qualified: 1,
    exact_split_decisions: 0,
    scenarios: [],
  },
  page: {
    schema: 'sf-research-api-v1',
    data_mode: 'FICTIONAL',
    execution_valid: false,
    certainty: 'SCENARIO_CONDITIONED',
    window: 'IS',
    study_id: 'fixture-study',
    decisions: [],
    total: 1,
    offset: 0,
    limit: 50,
    has_more: false,
    next_offset: null,
    continuation: null,
  },
  detail: null,
  chart: { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' },
};

const verified: AssuranceInput = {
  snapshot: evidence,
  failure: null,
  active: true,
  revalidating: false,
  leaseExpired: false,
  lastValidatedAt: Date.UTC(2026, 11, 26, 12, 0),
  renewalScope: 'FULL',
  selectedDecision: null,
};

function requireAssuranceElement(container: HTMLElement, kind: 'access' | 'data'): HTMLElement {
  const el = container.querySelector('[data-assurance="' + kind + '"]');
  if (!(el instanceof HTMLElement)) {
    throw new Error('Missing assurance element: ' + kind);
  }
  return el;
}

describe('SF-457 independently observable header assurance', () => {
  it('shows two accessible, text-labelled green indicators and canonical UTC details without live-region spam', () => {
    const { container } = render(<ConnectedAssurance input={verified} />);
    expect(container.querySelectorAll('details')).toHaveLength(2);
    expect(container.querySelectorAll('[role="status"]')).toHaveLength(0);
    for (const kind of ['access', 'data'] as const) {
      expect(classifyAssurance(kind, verified).tone).toBe('green');
      const parent = requireAssuranceElement(container, kind);
      expect(parent).toHaveAttribute('data-tone', 'green');
      expect(within(parent).getByText('Verified')).toBeInTheDocument();
    }
    fireEvent.click(screen.getByLabelText('Data validity: Verified'));
    expect(screen.getAllByText('Last check: 2026-12-26 12:00:00 UTC')).toHaveLength(2);
    const dataEl = requireAssuranceElement(container, 'data');
    expect(within(dataEl).getByText(/FULL — current snapshot and capability checked/)).toBeInTheDocument();
    expect(within(dataEl).getByText(/Capability status does not certify full-population child integrity/)).toBeInTheDocument();
    expect(within(dataEl).queryByText(/SF-444/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('Access authority: Verified'));
    expect(screen.getByText(/Readiness and authenticated mediated access succeeded/)).toBeInTheDocument();
  });

  it('marks both amber during background renewal without implying a new validation result', () => {
    const checking: AssuranceInput = { ...verified, revalidating: true };
    expect(classifyAssurance('access', checking).tone).toBe('amber');
    expect(classifyAssurance('data', checking).tone).toBe('amber');
    const { container } = render(<ConnectedAssurance input={checking} />);
    expect(container.querySelectorAll('[data-tone="amber"]')).toHaveLength(2);
    expect(screen.getAllByText('Checking')).toHaveLength(2);
  });

  it('marks Data validity red/Expired and Access authority neutral/Unverified on explicit 15s lease expiry', () => {
    const expired: AssuranceInput = {
      ...verified,
      snapshot: null,
      failure: null,
      revalidating: false,
      leaseExpired: true,
      lastValidatedAt: null,
    };
    const dataState = classifyAssurance('data', expired);
    const accessState = classifyAssurance('access', expired);
    expect(dataState.tone).toBe('red');
    expect(dataState.label).toBe('Expired');
    expect(accessState.tone).toBe('neutral');
    expect(accessState.label).toBe('Unverified');

    const { container } = render(<ConnectedAssurance input={expired} />);
    const dataEl = requireAssuranceElement(container, 'data');
    const accessEl = requireAssuranceElement(container, 'access');
    expect(dataEl).toHaveAttribute('data-tone', 'red');
    expect(accessEl).toHaveAttribute('data-tone', 'neutral');
    fireEvent.click(screen.getByLabelText('Data validity: Expired'));
    expect(within(dataEl).getByText(/Evidence lease expired without a completed renewal/)).toBeInTheDocument();
    expect(within(dataEl).getByText('Last check: Not currently verified')).toBeInTheDocument();
  });

  it('discloses opaque backend 503 as combined denial for both indicators', () => {
    const denied: AssuranceInput = {
      ...verified,
      snapshot: null,
      failure: new ConnectedFailure('EVIDENCE_UNAVAILABLE', true),
      revalidating: false,
      leaseExpired: false,
      lastValidatedAt: null,
    };
    const { container } = render(<ConnectedAssurance input={denied} />);
    expect(container.querySelectorAll('[data-tone="red"]')).toHaveLength(2);
    fireEvent.click(screen.getByLabelText('Data validity: Unavailable'));
    fireEvent.click(screen.getByLabelText('Access authority: Unavailable'));
    expect(screen.getAllByText(/does not distinguish access revocation from evidence invalidation/)).toHaveLength(2);
    expect(screen.getAllByText('Last check: Not currently verified')).toHaveLength(2);
  });

  it('keeps errors independent rather than asserting a nonexistent second API signal', () => {
    const invalid: AssuranceInput = {
      ...verified,
      snapshot: null,
      lastValidatedAt: null,
      failure: new ConnectedFailure('INVALID_RESPONSE', true),
    };
    expect(classifyAssurance('data', invalid).tone).toBe('red');
    expect(classifyAssurance('access', invalid).tone).toBe('neutral');
    const transport: AssuranceInput = { ...invalid, failure: new ConnectedFailure('TRANSPORT_DENIED') };
    expect(classifyAssurance('access', transport).tone).toBe('red');
    expect(classifyAssurance('data', transport).tone).toBe('neutral');
    const selection: AssuranceInput = { ...invalid, active: false, failure: new ConnectedFailure('INVALID_SELECTION') };
    expect(classifyAssurance('data', selection).tone).toBe('red');
    expect(classifyAssurance('access', selection).tone).toBe('neutral');
    const disconnected: AssuranceInput = { ...invalid, failure: new ConnectedFailure('DISCONNECTED', true) };
    expect(classifyAssurance('access', disconnected).tone).toBe('red');
    expect(classifyAssurance('data', disconnected).tone).toBe('red');
  });

  it('reports inactive or never loaded as neutral and selected chart scope without child-coverage claims', () => {
    const inactive: AssuranceInput = { ...verified, active: false, snapshot: null, lastValidatedAt: null };
    expect(classifyAssurance('access', inactive).tone).toBe('neutral');
    expect(classifyAssurance('data', inactive).tone).toBe('neutral');
    const pending: AssuranceInput = { ...inactive, active: true };
    expect(classifyAssurance('access', pending).tone).toBe('neutral');
    expect(classifyAssurance('data', pending).tone).toBe('neutral');
    const { container } = render(<ConnectedAssurance input={{ ...verified, selectedDecision: '2025-10-31T00:05:00+00:00' }} />);
    fireEvent.click(screen.getByLabelText('Data validity: Verified'));
    const dataEl = requireAssuranceElement(container, 'data');
    expect(within(dataEl).getByText(/selected decision and selected chart response checked/)).toBeInTheDocument();
  });
});
