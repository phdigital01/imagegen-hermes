import { Button, Codicon, Dialog, DialogContent, DialogHeader, DialogTitle, useQuery } from '@hermes/plugin-sdk'
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'

import { ID, rest } from '../api'
import { useImageGenT } from '../i18n'
import type { ReferenceImage } from '../types'

type Work = { desktop: boolean; client: string; campaign: string; sheet: string; revision: string; confirmed: boolean; vision: boolean }
type Row = { client: string; campaign: string; provider: string; model: string; cost: number; images: number; unknown_costs: number; failed_attempts: number; rejected_attempts: number }
type Summary = { compatibility: { ok: boolean; hermes: string; failed: string[]; checked: number }; spend: { month: string; total: number; breakdown: Row[] } }
type Sheet = { items: string[]; text: string; revision: string }
export type Delivery = { delivered_size?: string; review?: { issues: string[]; vision: string; references_checked: number } }
const initial: Work = { desktop: true, client: '', campaign: '', sheet: '', revision: '', confirmed: false, vision: false }
const Context = createContext(initial)
export const useDelivery = () => useContext(Context)

/** Keep client selection, sheet acknowledgement and consent out of saved presets. */
export function DeliveryProvider({ refs, children }: { refs: ReferenceImage[]; children: ReactNode }) {
  const t = useImageGenT()
  const [work, setWork] = useState(initial)
  const [open, setOpen] = useState(false)
  const [client, setClient] = useState('')
  const fingerprint = JSON.stringify(refs.map(r => [r.id, r.fixedProduct, r.subjectId, r.localPath, r.url, r.passport]))
  const [accepted, setAccepted] = useState('')
  const summary = useQuery({ queryKey: [ID, 'delivery'], queryFn: () => rest<Summary>('/delivery'), refetchInterval: open ? 15000 : 3600000 })
  const { client: name, sheet } = work
  const sheets = useQuery({
    queryKey: [ID, 'product-sheets', name, sheet], enabled: open && !!name, gcTime: 0,
    queryFn: () => rest<Sheet>('/delivery/sheets', 'POST', { client: name, sheet })
  })
  const current = sheets.data
  const fixed = refs.filter(r => r.fixedProduct)
  const confirmed = work.confirmed && accepted === fingerprint
  const needsCheck = !!fixed.length || !!sheet || !!current?.items.length
  const report = summary.data
  const status = report?.compatibility
  const rows = report?.spend.breakdown.filter(row => !name || row.client === name) || []
  const resetClient = (value: string) => {
    setWork({ ...initial, client: value })
    setClient(value)
  }
  useEffect(() => {
    if (open) void summary.refetch()
  }, [open])
  const changed = !!sheet && !!current && current.revision !== work.revision
  const pending = needsCheck && (!confirmed || changed)
  const input = 'mt-1 block w-full rounded-md border border-(--ui-stroke-secondary) bg-(--ui-bg) px-2 py-1.5 text-xs'
  return <Context.Provider value={{ ...work, confirmed: confirmed && !changed }}>
    <div className="flex shrink-0 items-center gap-2 border-b border-(--ui-stroke-secondary) px-3 py-1 text-[11px]">
      <button type="button" className="flex min-w-0 items-center gap-2 py-1 hover:text-(--ui-accent)" onClick={() => { setClient(name); setOpen(true) }}>
        <Codicon name="checklist" style={{ fontSize: 14 }} />
        <span className="shrink-0 font-medium">{t('delivery.title')}</span>
        <span className="truncate text-(--ui-text-tertiary)">{[name, work.campaign, sheet].filter(Boolean).join(' · ')}</span>
        <Codicon name="chevron-down" style={{ fontSize: 12 }} />
      </button>
      {work.vision && <span className="text-(--ui-accent)">{t('delivery.vision')}</span>}
      {(pending || status?.ok === false || summary.isError) && <button type="button" className="ml-auto text-amber-600" onClick={() => { setClient(name); setOpen(true) }}>{pending ? t('delivery.check') : t('delivery.compat')}</button>}
    </div>
    {children}
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="imagegen-ui max-h-[85vh] max-w-2xl overflow-y-auto">
        <DialogHeader><DialogTitle>{t('delivery.title')}</DialogTitle></DialogHeader>
        <div className="space-y-4 text-xs">
          <div className="flex flex-wrap items-end gap-2">
            <label className="min-w-32 flex-1">{t('delivery.client')}<input className={input} value={client} maxLength={80} onChange={e => setClient(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && client.trim() !== name) resetClient(client.trim()) }} /></label>
            <Button size="sm" variant="outline" onClick={() => client.trim() !== name ? resetClient(client.trim()) : name && void sheets.refetch()}>{t('delivery.load')}</Button>
            <label className="min-w-32 flex-1">{t('delivery.campaign')}<input className={input} value={work.campaign} maxLength={100} onChange={e => setWork({ ...work, campaign: e.target.value })} /></label>
          </div>
          {name && sheets.isError && <p role="alert">{t('delivery.unavailable')}</p>}
          {name && current && <label className="block">{t('delivery.sheet')}
            <select className={input} value={sheet} onChange={e => setWork({ ...work, sheet: e.target.value, confirmed: false, revision: '' })}>
              <option value="">{t('delivery.noSheet')}</option>
              {current.items.map(id => <option key={id} value={id}>{id}</option>)}
            </select>
          </label>}
          {current?.text && <div className="max-h-44 overflow-y-auto whitespace-pre-wrap rounded-md bg-(--ui-bg) p-3 leading-relaxed">{current.text}</div>}
          {fixed.map(ref => <div key={ref.id} className="break-words"><strong>{ref.label}</strong> {ref.passport || ref.userNotes}</div>)}
          {needsCheck && <label className="flex items-start gap-2"><input type="checkbox" checked={confirmed && !changed} disabled={!!sheet && !current?.revision} onChange={e => { setAccepted(fingerprint); setWork({ ...work, confirmed: e.target.checked, revision: current?.revision || '' }) }} />{t('delivery.ack')}</label>}
          <label className="flex items-start gap-2 border-t border-(--ui-stroke-secondary) pt-3"><input type="checkbox" checked={work.vision} onChange={e => setWork({ ...work, vision: e.target.checked })} />
            <span><strong>{t('delivery.vision')}</strong><span className="mt-1 block text-(--ui-text-secondary)">{t('delivery.visionCost')}</span></span>
          </label>
          {report && <section className="space-y-2 border-t border-(--ui-stroke-secondary) pt-3">
            <div className="flex justify-between font-medium"><span>{t('delivery.cost')} · {report.spend.month}</span><span>US$ {rows.reduce((sum, row) => sum + row.cost, 0).toFixed(4)}</span></div>
            <div className="max-h-40 overflow-auto">{rows.map((row, i) => <div key={i} className="flex justify-between gap-3 border-b border-(--ui-stroke-secondary) py-2">
              <div className="min-w-0 break-words">{[row.client, row.campaign, row.provider, row.model].filter(Boolean).join(' · ') || '—'}
                <div className="text-(--ui-text-tertiary)">{t('delivery.totals', { n: String(row.images), failed: String(row.failed_attempts), rejected: String(row.rejected_attempts), unknown: String(row.unknown_costs) })}</div>
              </div><span className="whitespace-nowrap">US$ {row.cost.toFixed(4)}</span>
            </div>)}</div>
          </section>}
          {status && <p className={status.ok ? 'text-(--ui-text-secondary)' : 'text-amber-600'}>Hermes {status.hermes} · {status.ok ? t('delivery.ok', { n: String(status.checked) }) : t('delivery.compat')} {status.failed.join(', ')}</p>}
          {summary.isError && <p role="alert">{t('delivery.compat')}</p>}
          <div className="flex justify-between"><Button variant="outline" size="sm" onClick={() => resetClient('')}>{t('delivery.reset')}</Button>
            <Button size="sm" onClick={() => { if (client.trim() !== name) resetClient(client.trim()); else setOpen(false) }}>{client.trim() !== name ? t('delivery.load') : t('delivery.done')}</Button></div>
        </div>
      </DialogContent>
    </Dialog>
  </Context.Provider>
}

export function DeliveryChecks({ items }: { items?: Delivery[] }) {
  const t = useImageGenT()
  return <>{items?.map(({ delivered_size, review }, index) => review && <p key={index} role="status" className={review.issues.length ? 'text-xs text-amber-600' : 'text-xs text-(--ui-text-secondary)'}>
    {items.length > 1 && '#' + (index + 1) + ' · '}{delivered_size} · {review.issues.length ? t('delivery.check') + ' — ' + review.issues.map(issue => t('qc.' + issue)).join(', ') : t('delivery.checked')}
    {review.vision === 'checked' && ' · ' + t('delivery.compared', { n: String(review.references_checked) })}
  </p>)}</>
}

export function GalleryCheck({ id }: { id: string }) {
  const query = useQuery({ queryKey: [ID, 'delivery-result', id], enabled: !!id, queryFn: () => rest<Delivery>('/gallery/item/' + encodeURIComponent(id)) })
  return query.data ? <DeliveryChecks items={[query.data]} /> : null
}
