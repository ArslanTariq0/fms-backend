from rest_framework.pagination import PageNumberPagination

class NormalPagination(PageNumberPagination):
    page_size = 10

    page_size_query_param = "page_size"

    def get_paginated_response(self, data):
        response = super(NormalPagination, self).get_paginated_response(data)
        response.data['total_pages'] = self.page.paginator.num_pages
        response.data['current_page']= self.page.number
        response.data['page_size']=self.page_size
        return response