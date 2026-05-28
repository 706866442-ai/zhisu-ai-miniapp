App({
  globalData: {
    appName: '智塑',
    apiBaseUrl: 'http://127.0.0.1:8000',
    historyKey: 'zhisu_history_records',
    profileKey: 'zhisu_user_profile',
    userIdKey: 'zhisu_user_id'
  },

  onLaunch() {
    let userId = wx.getStorageSync(this.globalData.userIdKey)
    if (!userId) {
      userId = 'u-' + Date.now() + '-' + Math.floor(Math.random() * 10000)
      wx.setStorageSync(this.globalData.userIdKey, userId)
    }
  }
})
