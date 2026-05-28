const app = getApp()

Page({
  data: {
    pending: null,
    activeStep: 0,
    errorMessage: '',
    locked: false,
    steps: [
      { title: '照片上传', desc: '读取你选择的照片并上传到后端服务。' },
      { title: '面部检测', desc: '检测有效人脸区域，过滤花朵、背景等误检。' },
      { title: '场景匹配', desc: '结合使用场景与偏好风格整理推荐方向。' },
      { title: 'AI 生成', desc: '调用大模型生成更自然的妆造方案。' }
    ]
  },

  onLoad() {
    const pending = wx.getStorageSync('zhisu_pending_makeup')
    if (!pending || !pending.imagePath) {
      this.setData({ errorMessage: '没有找到待分析照片，请返回妆造页重新选择。' })
      return
    }
    this.setData({ pending })
    this.startAnalyze()
  },

  setProgress(step) {
    this.setData({ activeStep: step })
  },

  startAnalyze() {
    if (this.data.locked) return
    const pending = this.data.pending
    if (!pending || !pending.imagePath) {
      this.setData({ errorMessage: '没有找到待分析照片，请返回妆造页重新选择。' })
      return
    }
    this.setData({ locked: true, errorMessage: '', activeStep: 0 })

    const timers = [
      setTimeout(() => this.setProgress(1), 700),
      setTimeout(() => this.setProgress(2), 1800),
      setTimeout(() => this.setProgress(3), 3200)
    ]

    wx.uploadFile({
      url: app.globalData.apiBaseUrl + '/api/analyze-face',
      filePath: pending.imagePath,
      name: 'file',
      timeout: 75000,
      formData: {
        scenario: pending.scenario,
        style: pending.style,
        profile: pending.profile || 'general'
      },
      success: (res) => {
        timers.forEach((timer) => clearTimeout(timer))
        this.setProgress(3)
        let data = null
        try {
          data = typeof res.data === 'string' ? JSON.parse(res.data) : res.data
        } catch (e) {
          this.setData({ errorMessage: '结果整理时遇到问题，请稍后再试一次。' })
          return
        }

        if (res.statusCode >= 200 && res.statusCode < 300 && data && data.success) {
          const result = this.buildResult(data, pending)
          wx.setStorageSync('zhisu_result', result)
          wx.setStorageSync('zhisu_image', pending.imagePath)
          wx.removeStorageSync('zhisu_pending_makeup')
          setTimeout(() => {
            wx.redirectTo({ url: '/pages/result/result' })
          }, 450)
        } else {
          const msg = this.toUserMessage(data && data.message ? data.message : '')
          this.setData({ errorMessage: msg })
        }
      },
      fail: (err) => {
        timers.forEach((timer) => clearTimeout(timer))
        console.error('上传分析失败', err)
        this.setData({ errorMessage: '分析暂时没有完成，请稍后重试。如果多次失败，可以尝试更换一张清晰正脸照片。' })
      },
      complete: () => {
        this.setData({ locked: false })
      }
    })
  },

  buildResult(data, pending) {
    const raw = data.result || {}
    const fallbackSteps = raw.steps || raw.advice || []
    const keywords = raw.keywords || this.makeKeywords(raw, pending)
    return {
      id: String(Date.now()) + '-' + Math.floor(Math.random() * 10000),
      createdAt: this.formatTime(new Date()),
      scenario: pending.scenario,
      scenarioName: pending.scenarioName || data.sceneName || '日常通勤',
      style: pending.style,
        profile: pending.profile || 'general',
      styleName: pending.styleName || data.styleName || '清透自然',
      profile: pending.profile || data.profile || 'general',
      profileName: pending.profileName || data.profileName || '日常生活',
      mode: data.mode || 'opencv-local-filter',
      source: raw.source || 'local-rule',
      llmUsed: raw.llmUsed ? true : false,
      llm: data.llm || {},
      aiSourceLabel: raw.llmUsed ? '千问 AI 生成' : '基础规则参考',
      summary: raw.summary || '已生成妆造建议。',
      keywords,
      makeupStyle: raw.makeupStyle || pending.styleName || '清透自然妆',
      faceShape: raw.faceShape || '未知',
      skinTone: raw.skinTone || '自然中性调',
      quality: raw.quality || data.message || '已完成基础分析',
      baseMakeup: raw.baseMakeup || '',
      eyeMakeup: raw.eyeMakeup || '',
      blush: raw.blush || '',
      lip: raw.lip || '',
      hairAdvice: raw.hairAdvice || '',
      sceneAdvice: raw.sceneAdvice || '',
      makeupGoal: raw.makeupGoal || '',
      suitabilityReason: raw.suitabilityReason || '',
      toolKit: raw.toolKit || [],
      routineSteps: raw.routineSteps || [],
      avoidList: raw.avoidList || [],
      touchUpAdvice: raw.touchUpAdvice || '',
      steps: fallbackSteps,
      tips: raw.tips || [],
      llmError: raw.llmError || '',
      features: raw.features || {},
      advice: raw.advice || [],
      file: data.file || {},
      image: data.image || {},
      detection: data.detection || {},
      vision: data.vision || {},
      visualAnalysis: raw.visualAnalysis || {}
    }
  },

  toUserMessage(message) {
    if (!message) return '分析暂时没有完成，请换一张清晰正脸照片后重试。'
    if (message.indexOf('未检测到') >= 0 || message.indexOf('正脸') >= 0 || message.indexOf('误检') >= 0) {
      return '暂未识别到适合分析的清晰正脸，请更换单人、无遮挡、光线更好的照片。'
    }
    if (message.indexOf('解码') >= 0 || message.indexOf('文件') >= 0) {
      return '照片读取失败，请重新选择一张 JPG 或 PNG 格式图片。'
    }
    return '分析暂时没有完成，请稍后重试。'
  },

  makeKeywords(raw, pending) {
    const list = []
    if (pending.styleName) list.push(pending.styleName.replace('妆', ''))
    if (pending.scenarioName) list.push(pending.scenarioName)
    if (raw.llmUsed) list.push('AI建议')
    else list.push('基础建议')
    return list.slice(0, 4)
  },

  formatTime(date) {
    const pad = (n) => (n < 10 ? '0' + n : '' + n)
    return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate()) + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes())
  },

  retry() {
    this.startAnalyze()
  },

  backMakeup() {
    wx.switchTab({ url: '/pages/makeup/makeup' })
  }
})
