import { Typography } from 'antd'

/** Keep long archive explanations compact, with the full value available on demand. */
export default function FilteredText({ value }: { value?: string | null }) {
  return (
    <Typography.Paragraph
      style={{ marginBottom: 0, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}
      ellipsis={{ rows: 2, expandable: 'collapsible', symbol: expanded => expanded ? '收起' : '展开' }}
    >
      {value || '-'}
    </Typography.Paragraph>
  )
}
