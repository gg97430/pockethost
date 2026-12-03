/** Host-local operator file. Requests and deployment snapshots cannot set it. */
export const webOperatorPolicy = (appId?: string) => {
  const fallback = {
    maxCpuMillicores: 4000,
    maxVolumeMiB: 2048,
    maxTotalMiB: 4096,
    unboundedMemory: false,
    unboundedStorage: [] as string[],
  }
  if (!appId || !/^[a-z0-9]{15}$/.test(appId)) return fallback
  try {
    const raw = toString($os.readFile('/etc/kolab/web-app-overrides.json'))
    if (raw.length > 65536) return fallback
    const data = JSON.parse(raw)
    if (data.version !== 1) return fallback
    const item = data.applications?.[appId]
    if (!item || typeof item !== 'object' || Array.isArray(item)) return fallback
    const maxVolumeMiB = item.maxVolumeMiB ?? 2048,
      maxTotalMiB = item.maxTotalMiB ?? 4096
    const unboundedMemory = item.unboundedMemory ?? false,
      unboundedStorage = item.unboundedStorage ?? []
    if (
      !Number.isInteger(maxVolumeMiB) ||
      maxVolumeMiB < 2048 ||
      maxVolumeMiB > 1048576 ||
      !Number.isInteger(maxTotalMiB) ||
      maxTotalMiB < maxVolumeMiB ||
      maxTotalMiB > 4194304 ||
      typeof unboundedMemory !== 'boolean' ||
      !Array.isArray(unboundedStorage) ||
      unboundedStorage.length > 4 ||
      unboundedStorage.some((name: unknown) => typeof name !== 'string' || !/^[a-z][a-z0-9-]{0,30}$/.test(name))
    )
      return fallback
    const cpu = item.maxCpuMillicores
    const maxCpuMillicores = Number.isInteger(cpu) && cpu >= 4000 && cpu <= 32000 ? cpu : fallback.maxCpuMillicores
    return {
      maxCpuMillicores,
      maxVolumeMiB,
      maxTotalMiB,
      unboundedMemory,
      unboundedStorage: unboundedStorage as string[],
    }
  } catch {
    return fallback
  }
}
