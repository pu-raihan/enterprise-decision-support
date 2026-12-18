import axios, { type AxiosInstance } from 'axios'

const baseURL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

export const httpClient: AxiosInstance = axios.create({
  baseURL,
  timeout: 12_000,
  headers: { Accept: 'application/json' },
})

export function apiBaseUrl(): string {
  return baseURL
}