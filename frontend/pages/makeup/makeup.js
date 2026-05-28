Page({
  data: {
    imagePath: '',
    selectedScenario: 'daily',
    selectedStyle: 'natural',
    currentProfile: 'campus',
    currentProfileName: '校园成长',
    scenarioOptions: [
      { value: 'daily', name: '日常通勤', desc: '自然、干净、低负担，适合日常出门' },
      { value: 'campus', name: '校园拍照', desc: '清透、有气色、上镜感更好' },
      { value: 'date', name: '轻约会', desc: '柔和、亲和、保留氛围感' },
      { value: 'interview', name: '面试/证件照', desc: '精神、得体、轮廓清晰' },
      { value: 'party', name: '朋友聚会', desc: '轻松、有亮点、不过分夸张' }
    ],
    styleOptions: [
      { value: 'natural', name: '清透自然', desc: '轻薄、干净、日常' },
      { value: 'sweet', name: '元气甜美', desc: '气色、亲和、活力' },
      { value: 'gentle', name: '温柔氛围', desc: '柔和、低饱和、氛围感' },
      { value: 'advanced', name: '高级淡妆', desc: '克制、质感、轮廓感' },
      { value: 'clean', name: '干净通勤', desc: '利落、自然、有精神' }
    ]
  },

  onShow() {
    const pendingImage = wx.getStorageSync('zhisu_last_makeup_image') || ''
    const profile = wx.getStorageSync(app.globalData.profileKey) || { value: 'campus', name: '校园成长' }
    this.setData({ currentProfile: profile.value || 'campus', currentProfileName: profile.name || '校园成长' })
    if (pendingImage && !this.data.imagePath) {
      this.setData({ imagePath: pendingImage })
    }
  },

  selectScenario(e) {
    this.setData({ selectedScenario: e.currentTarget.dataset.value })
  },

  selectStyle(e) {
    this.setData({ selectedStyle: e.currentTarget.dataset.value })
  },

  choosePhoto() {
    wx.chooseImage({
      count: 1,
      sizeType: ['compressed'],
      sourceType: ['album', 'camera'],
      success: (res) => {
        const imagePath = res.tempFilePaths[0]
        this.setData({ imagePath })
        wx.setStorageSync('zhisu_last_makeup_image', imagePath)
      },
      fail: () => {
        wx.showToast({ title: '未选择照片', icon: 'none' })
      }
    })
  },

  startAnalyze() {
    if (!this.data.imagePath) {
      wx.showToast({ title: '请先上传照片', icon: 'none' })
      return
    }
    const scenarioName = this.getScenarioName(this.data.selectedScenario)
    const styleName = this.getStyleName(this.data.selectedStyle)
    wx.setStorageSync('zhisu_pending_makeup', {
      imagePath: this.data.imagePath,
      scenario: this.data.selectedScenario,
      scenarioName,
      style: this.data.selectedStyle,
      styleName,
      profile: this.data.currentProfile,
      profileName: this.data.currentProfileName
    })
    wx.navigateTo({ url: '/pages/analyzing/analyzing' })
  },

  getScenarioName(value) {
    const target = this.data.scenarioOptions.find((item) => item.value === value)
    return target ? target.name : '日常通勤'
  },

  getStyleName(value) {
    const target = this.data.styleOptions.find((item) => item.value === value)
    return target ? target.name : '清透自然'
  },

  goHistory() {
    wx.navigateTo({ url: '/pages/history/history' })
  }
})
