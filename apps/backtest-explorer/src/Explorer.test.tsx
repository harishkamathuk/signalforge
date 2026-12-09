import '@testing-library/jest-dom/vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it } from 'vitest'
import { Explorer } from './Explorer'

afterEach(cleanup)

const pathGroup = () => screen.getByRole('radiogroup', { name: 'Outcome comparison' })
const priceSummary = () => screen.getByRole('region', { name: 'Price levels' })
const timeline = () => screen.getByRole('region', { name: 'Decision timeline' })

const examples = [
  ['S02', 'Reference', 'High before low', 'Target hit', '+1.5R', '92,000', 'Target hit'],
  ['S02', 'Reference', 'Low before high', 'Stopped out', '−1R', '89,500', 'Stopped out'],
  ['S02', 'Adverse', 'High before low', 'Target hit', 'Not specified in prototype', 'Unavailable', 'Target hit'],
  ['S02', 'Adverse', 'Low before high', 'Stopped out', 'Not specified in prototype', 'Unavailable', 'Stopped out'],
  ['S01', 'Reference', 'High before low', 'Entered, then stopped out', '−1R', '89,500', 'Stopped out'],
  ['S01', 'Reference', 'Low before high', 'Invalidated before entry', 'Unavailable · no fill', 'Unavailable', 'Expired unfilled'],
  ['S01', 'Adverse', 'High before low', 'Entered, then stopped out', 'Not specified in prototype', 'Unavailable', 'Stopped out'],
  ['S01', 'Adverse', 'Low before high', 'Invalidated before entry', 'Unavailable · no fill', 'Unavailable', 'Expired unfilled'],
  ['F1', 'Reference', 'High before low', 'Expired without entry', 'Unavailable · no fill', 'Unavailable', 'Expired unfilled'],
  ['F1', 'Reference', 'Low before high', 'Expired without entry', 'Unavailable · no fill', 'Unavailable', 'Expired unfilled'],
  ['F1', 'Adverse', 'High before low', 'Blocked by earlier OPEN setup', 'Unavailable · no fill', 'Unavailable', 'Blocked'],
  ['F1', 'Adverse', 'Low before high', 'Blocked by earlier OPEN setup', 'Unavailable · no fill', 'Unavailable', 'Blocked'],
] as const

describe('fictional scenario selection', () => {
  it.each(examples)('%s / %s / %s displays %s', async (id, profile, path, headline, grossR, exit, terminal) => {
    const user = userEvent.setup()
    render(<Explorer />)
    await user.selectOptions(screen.getByLabelText('Fictional case'), id)
    await user.click(screen.getByRole('radio', { name: profile }))
    const card = within(pathGroup()).getByRole('radio', { name: `${path} ${headline}` })
    await user.click(within(pathGroup()).getByText(path, { exact: true }))

    expect(card).toBeChecked()
    expect(card).toHaveAccessibleDescription(expect.stringContaining(grossR))
    expect(screen.getByRole('status')).toHaveTextContent(`${path} · ${profile}`)
    expect(within(priceSummary()).getByText('Modeled exit').nextElementSibling).toHaveTextContent(exit)
    expect(within(timeline()).getByText(terminal, { exact: true })).toBeVisible()

    if (grossR === 'Unavailable · no fill') {
      expect(within(priceSummary()).getByText('Modeled entry').nextElementSibling).toHaveTextContent('Unavailable')
      expect(within(timeline()).queryByText('Modeled entry')).toBeNull()
    }
    if (headline === 'Invalidated before entry') {
      expect(within(timeline()).getByText('Armed')).toBeVisible()
      expect(within(timeline()).getByText('Invalidated')).toBeVisible()
    }
    if (terminal === 'Blocked') {
      expect(within(timeline()).getByText(/prevented creation of a second opportunity/)).toBeVisible()
      expect(within(timeline()).queryByText('Second setup armed')).toBeNull()
    }
  })

  it('starts with both reference outcomes and the causal explanation', () => {
    render(<Explorer />)
    expect(screen.getByLabelText('Fictional case')).toHaveValue('S02')
    expect(screen.getByRole('radio', { name: 'Reference' })).toBeChecked()
    expect(within(pathGroup()).getByRole('radio', { name: 'High before low Target hit' })).toBeChecked()
    expect(within(pathGroup()).getByText('+1.5R')).toBeVisible()
    expect(within(pathGroup()).getByText('−1R')).toBeVisible()
    expect(screen.getByText(/When the high comes first/)).toBeVisible()
  })

  it('keeps assumptions independent and resets only the path when changing case', async () => {
    const user = userEvent.setup()
    render(<Explorer />)
    const high = within(pathGroup()).getByRole('radio', { name: /High before low/ })
    high.focus()
    await user.keyboard('{ArrowRight}')
    await waitFor(() => expect(within(pathGroup()).getByRole('radio', { name: /Low before high/ })).toBeChecked())

    const decision = within(timeline()).getByText('23:50 UTC').getAttribute('datetime')
    await user.click(screen.getByRole('radio', { name: 'Adverse' }))
    expect(within(pathGroup()).getByRole('radio', { name: /Low before high/ })).toBeChecked()
    expect(within(pathGroup()).getAllByText('Not specified in prototype')).toHaveLength(2)
    expect(within(timeline()).getByText('23:50 UTC')).toHaveAttribute('datetime', decision)

    const details = screen.getByText('Technical details').closest('details')
    expect(details).not.toHaveAttribute('open')
    await user.click(screen.getByText('Technical details'))
    expect(details).toHaveAttribute('open')
    expect(screen.getByText('BTC_OLHC_PATH_V1')).toBeVisible()
    expect(screen.getByText('ADVERSE_RAW')).toBeVisible()

    await user.selectOptions(screen.getByLabelText('Fictional case'), 'F1')
    expect(screen.getByRole('radio', { name: 'Adverse' })).toBeChecked()
    expect(within(pathGroup()).getByRole('radio', { name: /High before low/ })).toBeChecked()
    expect(screen.getByText('BTC_OHLC_PATH_V1')).toBeVisible()
  })
})
