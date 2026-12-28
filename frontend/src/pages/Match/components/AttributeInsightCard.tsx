import { Card, Descriptions, Empty, Space, Typography } from 'antd'
import type { MatchReviewDetail } from '../../../services/api'

const { Text } = Typography

type Props = { detail: MatchReviewDetail }

export default function AttributeInsightCard({ detail }: Props) {
  const modelSpecs = detail.model_specs ?? []
  const matchAttrs = detail.match_attrs ?? []

  return (
    <Card size="small" title="品类属性" styles={{ body: { padding: 8 } }}>
      <Space direction="vertical" size={12} style={{ width: '100%' }}>
        <div>
          <Text strong>当前型号属性</Text>
          {modelSpecs.length === 0 ? (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无当前型号属性" />
          ) : (
            <Descriptions size="small" column={1} bordered style={{ marginTop: 8 }}>
              {modelSpecs.map(spec => (
                <Descriptions.Item key={spec.id} label={spec.spec_name}>
                  {spec.spec_value || '-'} {Object.prototype.hasOwnProperty.call(detail.task_specs ?? {}, spec.spec_name) && <Text type="secondary">（任务值）</Text>}
                </Descriptions.Item>
              ))}
            </Descriptions>
          )}
        </div>

        <div>
          <Text strong>本条自动补充属性</Text>
          {matchAttrs.length === 0 ? (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无自动补充属性" />
          ) : (
            <Descriptions size="small" column={1} bordered style={{ marginTop: 8 }}>
              {matchAttrs.map(attr => (
                <Descriptions.Item key={attr.id} label={attr.attr_name}>
                  {attr.attr_value || '-'}
                </Descriptions.Item>
              ))}
            </Descriptions>
          )}
        </div>
      </Space>
    </Card>
  )
}
