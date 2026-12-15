import { Form, InputNumber, Select, Space, Switch } from 'antd'

const quantityRules = [{ required: true, type: 'integer' as const, min: 0, max: 2147483647, message: '请输入 0~2147483647 的整数' }]

export default function SalesQuantityConditionFields() {
  return <>
    <Form.Item label="启用销量条件" name="sales_enabled" valuePropName="checked"
      extra="按原始数据的当期销量判断，空销量不命中。过滤零销量请选择「等于」并填写 0；其他条件留空即不额外限制。">
      <Switch />
    </Form.Item>
    <Form.Item noStyle shouldUpdate={(prev, next) => prev.sales_enabled !== next.sales_enabled || prev.sales_op !== next.sales_op}>
      {({ getFieldValue }) => getFieldValue('sales_enabled') ? (
        <Space align="start" size={16} wrap>
          <Form.Item label="销量关系" name="sales_op" rules={[{ required: true, message: '请选择销量关系' }]}>
            <Select style={{ width: 140 }} options={[
              { value: 'eq', label: '等于' }, { value: 'lt', label: '小于' },
              { value: 'lte', label: '小于等于' }, { value: 'gt', label: '大于' },
              { value: 'gte', label: '大于等于' }, { value: 'between', label: '区间（含边界）' },
            ]} />
          </Form.Item>
          {getFieldValue('sales_op') === 'between' ? <>
            <Form.Item label="销量下限" name="sales_min" rules={quantityRules}>
              <InputNumber min={0} max={2147483647} precision={0} style={{ width: 160 }} />
            </Form.Item>
            <Form.Item label="销量上限" name="sales_max" dependencies={['sales_min']} rules={[
              ...quantityRules,
              ({ getFieldValue: read }) => ({ validator(_, value) {
                return value == null || read('sales_min') == null || value >= read('sales_min')
                  ? Promise.resolve() : Promise.reject(new Error('销量区间下限不能大于上限'))
              } }),
            ]}>
              <InputNumber min={0} max={2147483647} precision={0} style={{ width: 160 }} />
            </Form.Item>
          </> : (
            <Form.Item label="销量" name="sales_value" rules={quantityRules}>
              <InputNumber min={0} max={2147483647} precision={0} style={{ width: 160 }} />
            </Form.Item>
          )}
        </Space>
      ) : null}
    </Form.Item>
  </>
}
