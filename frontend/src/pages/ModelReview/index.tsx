import { Alert } from 'antd'
import { Navigate, useSearchParams } from 'react-router-dom'
import { cleanJobIdFromParam, modelReviewUrl } from '../../utils/modelReview'

/** Keep existing bookmarks working after integrating the tools into Match. */
export default function ModelReviewPage() {
  const [params] = useSearchParams()
  const job = cleanJobIdFromParam(params.get('clean_job_id'))
  return job ? <Navigate replace to={modelReviewUrl(job, params.get('status'))} />
    : <Alert type="error" message="请从清洗任务进入型号核对与属性" />
}
