import type { ComputedRef } from 'vue'
import { api } from 'src/services'
import type { Article } from 'src/services/api'
import useAsync from 'src/utils/use-async'
import { isBug } from 'src/qa-bug'

interface useFavoriteArticleProps {
  isFavorited: ComputedRef<boolean>
  articleSlug: ComputedRef<string>
  onUpdate: (newArticle: Article) => void
}

export function useFavoriteArticle({ isFavorited, articleSlug, onUpdate }: useFavoriteArticleProps) {
  const favoriteArticle = async () => {
    const requestor = isFavorited.value ? api.articles.deleteArticleFavorite : api.articles.createArticleFavorite
    const article = await requestor(articleSlug.value).then(res => res.data.article)
    onUpdate(isBug('fav-count-stale') ? { ...article, favoritesCount: article.favoritesCount + (article.favorited ? -1 : 1) } : article)
  }

  const { active, run } = useAsync(favoriteArticle)

  return {
    favoriteProcessGoing: active,
    favoriteArticle: run,
  }
}
