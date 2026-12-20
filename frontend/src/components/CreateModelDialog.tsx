import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Modal, type ModalProps } from 'antd'
import './CreateModelDialog.css'

const padding = 24
const divider = 24
const minForm = 420
const minPreview = 220
const clamp = (n: number, min: number, max: number) => Math.max(min, Math.min(n, max))

export function dialogLayout(viewport: number, hasPreview: boolean, preferred?: number, ratio?: number) {
  const max = Math.max(0, viewport - 32)
  const split = hasPreview && max >= 760
  const min = Math.min(max, split ? 760 : 480)
  const width = clamp(preferred ?? (hasPreview ? 960 : 720), min, max)
  const available = width - padding * 2 - divider
  const form = split ? clamp(Math.round(available * (ratio ?? 2 / 3)), minForm, available - minPreview) : width - padding * 2
  const preview = split ? available - form : width - padding * 2
  return { width, min, max, split, available, form, preview }
}

type HandleProps = {
  side: 'left' | 'right' | 'divider'
  label: string
  value: number
  min: number
  max: number
  onChange: (value: number) => void
}

function ResizeHandle({ side, label, value, min, max, onChange }: HandleProps) {
  const start = useRef({ x: 0, value: 0 })
  // The dialog stays centered, so each outer edge travels half the width change.
  const scale = side === 'divider' ? 1 : side === 'left' ? -2 : 2
  const update = (next: number) => onChange(clamp(Math.round(next), min, max))
  return (
    <div
      className={`model-resize model-resize-${side}`}
      role="separator"
      aria-label={label}
      aria-orientation="vertical"
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={value}
      aria-valuetext={`${value} 像素`}
      tabIndex={0}
      title={label}
      onPointerDown={event => {
        if (event.button !== 0 || !event.isPrimary) return
        event.preventDefault()
        start.current = { x: event.clientX, value }
        event.currentTarget.setPointerCapture(event.pointerId)
      }}
      onPointerMove={event => {
        if (event.currentTarget.hasPointerCapture(event.pointerId)) {
          update(start.current.value + (event.clientX - start.current.x) * scale)
        }
      }}
      onKeyDown={event => {
        if (event.key === 'Home') update(min)
        else if (event.key === 'End') update(max)
        else if (event.key === 'ArrowLeft') update(value - 16 * Math.sign(scale))
        else if (event.key === 'ArrowRight') update(value + 16 * Math.sign(scale))
        else return
        event.preventDefault()
      }}
    />
  )
}

type DialogProps = ModalProps & { renderPreview?: (imageSize: number) => ReactNode }

export default function CreateModelDialog({ open, children, renderPreview, ...props }: DialogProps) {
  const [viewport, setViewport] = useState(window.innerWidth)
  const [width, setWidth] = useState<number>()
  const [ratio, setRatio] = useState<number>()
  useEffect(() => {
    if (!open) {
      setWidth(undefined)
      setRatio(undefined)
      return
    }
    const resize = () => setViewport(window.innerWidth)
    resize()
    window.addEventListener('resize', resize)
    return () => window.removeEventListener('resize', resize)
  }, [open])

  const layout = dialogLayout(viewport, Boolean(renderPreview), width, ratio)
  const edge = { min: layout.min, max: layout.max, value: layout.width, onChange: setWidth }
  return (
    <Modal {...props} open={open} width={layout.width} style={renderPreview ? { top: 24 } : undefined}
      styles={{ content: { paddingInline: padding } }}>
      <div className={layout.split ? 'model-dialog-split' : renderPreview ? 'model-dialog-stacked' : undefined}>
        <div className="model-dialog-form">{children}</div>
        {layout.split && <ResizeHandle side="divider" label="调整表单和商品图片宽度"
          min={minForm} max={layout.available - minPreview} value={layout.form}
          onChange={next => setRatio(next / layout.available)} />}
        {renderPreview && <div className="model-dialog-preview" style={{ width: layout.preview }}>
          {renderPreview(Math.max(1, Math.min(layout.preview - 20, 640)))}
        </div>}
      </div>
      {layout.max > layout.min && <>
        <ResizeHandle side="left" label="拖动左边缘调整弹窗宽度" {...edge} />
        <ResizeHandle side="right" label="拖动右边缘调整弹窗宽度" {...edge} />
      </>}
    </Modal>
  )
}
