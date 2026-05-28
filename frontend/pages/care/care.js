const app = getApp()

Page({
  data: {
    dailyQuote: '适合自己的风格，比追求单一标准更重要。',
    historyCount: 0,
    llmCount: 0,
    serverFeedbackCount: 0,
    topScenesText: '暂无服务端反馈',
    journalText: '',
    careCards: [
      { icon: '🌱', title: '多元审美', desc: '不同脸型、肤色和风格都有适合自己的表达方式，不需要追求单一模板。' },
      { icon: '🪞', title: '自信表达', desc: '形象管理的目的不是否定自己，而是帮助你在不同场景中更自然地表达。' },
      { icon: '🎒', title: '场景得体', desc: '校园、面试、约会、聚会的重点不同，得体比盲目追求夸张更重要。' },
      { icon: '🧡', title: '温和建议', desc: '系统建议仅供参考，不做颜值评分，也不用于评价个人价值。' }
    ]
  },

  onShow() {
    const records = wx.getStorageSync(app.globalData.historyKey) || []
    let llmCount = 0
    for (let i = 0; i < records.length; i += 1) {
      if (records[i].llmUsed) llmCount += 1
    }
    this.setData({
      historyCount: records.length,
      llmCount,
      journalText: wx.getStorageSync('zhisu_today_journal') || ''
    })
    this.loadGrowthReport()
  },

  onJournalInput(e) {
    this.setData({ journalText: e.detail.value })
  },

  saveJournal() {
    wx.setStorageSync('zhisu_today_journal', this.data.journalText)
    wx.showToast({ title: '已保存', icon: 'success' })
  },

  goHistory() {
    wx.navigateTo({ url: '/pages/history/history' })
  },

  loadGrowthReport() {
    const userId = wx.getStorageSync(app.globalData.userIdKey) || 'anonymous'
    wx.request({
      url: app.globalData.apiBaseUrl + '/api/growth-report',
      data: { userId },
      timeout: 8000,
      success: (res) => {
        if (!res.data || !res.data.success) return
        const top = (res.data.topScenes || []).map(item => item[0]).slice(0, 3).join('、')
        this.setData({
          serverFeedbackCount: res.data.feedbackCount || 0,
          topScenesText: top || '暂无记录'
        })
      },
      fail: () => {}
    })
  }
})
