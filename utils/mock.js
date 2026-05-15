const faceSummary = {
  faceType: '偏长椭圆脸',
  skinTone: '暖调自然肤色',
  eyeStyle: '平直微上扬眼型',
  browStyle: '适合自然弯眉与微挑眉尾',
  lips: '更适合水光唇与低饱和豆沙唇',
  suggestion: ['轻透底妆', '提升眉眼立体度', '横向腮红更显元气', '低饱和唇妆增强氛围感']
}

const dailyCards = [
  { title: '校园日常妆', desc: '清透自然，适合上课与通勤', cover: 'cover-daily-1', tag: '5分钟快妆' },
  { title: '面试干练妆', desc: '妆面克制，突出精神感', cover: 'cover-daily-2', tag: '利落专业' }
]

const dateCards = [
  { title: '氛围约会妆', desc: '柔和眼妆与唇色，更有记忆点', cover: 'cover-date-1', tag: '氛围感' },
  { title: '聚会出片妆', desc: '增强修容与镜头表现力', cover: 'cover-date-2', tag: '拍照友好' }
]

const styles = [
  { title: '清透日常系', desc: '底妆轻薄、眉眼自然，适合高频使用场景', badge: '通勤 / 校园' },
  { title: '氛围约会系', desc: '柔雾眼妆、卧蚕提亮、唇部更显气质', badge: '约会 / 聚餐' },
  { title: '面试表达系', desc: '提升可信赖感和精气神，避免妆感过重', badge: '面试 / 汇报' },
  { title: '活动出片系', desc: '强调轮廓和持妆，适合舞台与镜头', badge: '活动 / 拍摄' }
]

const scenarios = [
  { title: '约会场景', desc: '关键词：亲和力、氛围感、低攻击性', badge: '推荐：豆沙唇 / 柔雾眼妆' },
  { title: '面试场景', desc: '关键词：干净、利落、可信赖', badge: '推荐：自然眉 / 雾面底妆' },
  { title: '校园通勤', desc: '关键词：快速、轻便、稳定', badge: '推荐：防晒提亮 / 奶杏唇' },
  { title: '活动拍照', desc: '关键词：立体度、持妆、镜头表现', badge: '推荐：修容加强 / 高光点亮' }
]

module.exports = {
  faceSummary,
  dailyCards,
  dateCards,
  styles,
  scenarios
}
