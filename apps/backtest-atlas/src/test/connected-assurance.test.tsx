import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ConnectedAssurance, classifyAssurance, type AssuranceInput } from '@/components/workstation/ConnectedAssurance';
import { ConnectedFailure, type ConnectedSnapshot } from '@/research/connected-client';

const evidence = { chart: { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' } } as ConnectedSnapshot;
const verified: AssuranceInput = {
  snapshot: evidence, failure: null, active: true, revalidating: false,
  lastValidatedAt: Date.UTC(2026, 11, 26, 12, 0), renewalScope: 'FULL', selectedDecision: null,
};

describe('SF-457 independently observable header assurance', () => {
  it('shows two accessible, text-labelled green indicators and expandable verified scope', () => {
    const { container } = render(<ConnectedAssurance input={verified} />);
    expect(container.querySelectorAll('details')).toHaveLength(2);
    for (const kind of ['access', 'data'] as const) {
      expect(classifyAssurance(kind, verified).tone).toBe('green');
      const parent = container.querySelector('[data-assurance="' + kind + '"]')!;
      expect(parent).toHaveAttribute('data-tone', 'green');
      const summary = within(parent as HTMLElement).getByText('Verified');
      expect(summary).toHaveAttribute('role', 'status');
    }
    fireEvent.click(screen.getByLabelText('Data validity: Verified. Show validation details'));
    expect(screen.getAllByText(/Last check:/)).toHaveLength(2);
    expect(within(container.querySelector('[data-assurance="data"]') as HTMLElement).getByText(/FULL — current snapshot and capability checked/)).toBeInTheDocument();
    expect(screen.getByText(/does not certify full-population child integrity/)).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('Access authority: Verified. Show validation details'));
    expect(screen.getByText(/Readiness and authenticated mediated access succeeded/)).toBeInTheDocument();
  });

  it('marks both amber during background renewal without implying a new validation result', () => {
    const checking = { ...verified, revalidating: true };
    expect(classifyAssurance('access', checking).tone).toBe('amber');
    expect(classifyAssurance('data', checking).tone).toBe('amber');
    const { container } = render(<ConnectedAssurance input={checking} />);
    expect(container.querySelectorAll('[data-tone="amber"]')).toHaveLength(2);
    expect(screen.getAllByText('Checking')).toHaveLength(2);
  });

  it('discloses opaque backend 503 as combined denial for both indicators', () => {
    const denied: AssuranceInput = {
      ...verified, snapshot: null, failure: new ConnectedFailure('EVIDENCE_UNAVAILABLE', true),
      revalidating: false, lastValidatedAt: null,
    };
    const { container } = render(<ConnectedAssurance input={denied} />);
    expect(container.querySelectorAll('[data-tone="red"]')).toHaveLength(2);
    fireEvent.click(screen.getByLabelText('Data validity: Unavailable. Show validation details'));
    fireEvent.click(screen.getByLabelText('Access authority: Unavailable. Show validation details'));
    expect(screen.getAllByText(/does not distinguish access revocation from evidence invalidation/)).toHaveLength(2);
    expect(screen.queryByText(/Last check: 12/)).not.toBeInTheDocument();
  });

  it('keeps errors independent rather than asserting a nonexistent second API signal', () => {
    const invalid = { ...verified, snapshot: null, lastValidatedAt: null, failure: new ConnectedFailure('INVALID_RESPONSE', true) };
    expect(classifyAssurance('data', invalid).tone).toBe('red');
    expect(classifyAssurance('access', invalid).tone).toBe('neutral');
    const transport = { ...invalid, failure: new ConnectedFailure('TRANSPORT_DENIED') };
    expect(classifyAssurance('access', transport).tone).toBe('red');
    expect(classifyAssurance('data', transport).tone).toBe('neutral');
    const selection = { ...invalid, failure: new ConnectedFailure('INVALID_SELECTION') };
    expect(classifyAssurance('data', selection).tone).toBe('red');
    const expired = { ...invalid, failure: new ConnectedFailure('DISCONNECTED', true) };
    expect(classifyAssurance('access', expired).tone).toBe('red');
    expect(classifyAssurance('data', expired).tone).toBe('red');
  });

  it('reports inactive or never loaded as neutral and selected chart scope without child-coverage claims', () => {
    const inactive = { ...verified, active: false, snapshot: null, lastValidatedAt: null };
    expect(classifyAssurance('access', inactive).tone).toBe('neutral');
    expect(classifyAssurance('data', inactive).tone).toBe('neutral');
    const pending = { ...inactive, active: true };
    expect(classifyAssurance('access', pending).tone).toBe('neutral');
    expect(classifyAssurance('data', pending).tone).toBe('neutral');
    const { container } = render(<ConnectedAssurance input={{ ...verified, selectedDecision: '2025-10-31T00:05:00+00:00' }} />);
    fireEvent.click(screen.getByLabelText('Data validity: Verified. Show validation details'));
    expect(within(container.querySelector('[data-assurance="data"]') as HTMLElement).getByText(/selected decision and selected chart response checked/)).toBeInTheDocument();
  });
});
